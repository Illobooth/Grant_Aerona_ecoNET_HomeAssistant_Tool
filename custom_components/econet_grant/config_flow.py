
"""Config flow for EcoNet Grant Aerona integration."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.components import persistent_notification
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from . import discovery
from .api import AuthError, EconetApi, EconetClient
from .const import (
    CONF_AUTO_REVERT,
    CONF_CLOUD_PASSWORD,
    CONF_CLOUD_USERNAME,
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PUSH_NOTIFICATIONS,
    CONF_REVERT_NOTIFY_SERVICE,
    CONF_RETENTION_DAYS,
    CONF_SAFE_MODE,
    CONF_SLOW_POLL_INTERVAL,
    CONF_USERNAME,
    DATA_RETENTION_DAYS,
    DEFAULT_AUTO_REVERT,
    DEFAULT_PUSH_NOTIFICATIONS,
    DEFAULT_SAFE_MODE,
    DEFAULT_SLOW_POLL_MINUTES,
    DEFAULT_USERNAME,
    DOMAIN,
    MIN_SLOW_POLL_MINUTES,
    MAX_SLOW_POLL_MINUTES,
)

_LOGGER = logging.getLogger(__name__)

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_USERNAME, default=DEFAULT_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
    }
)


def _normalise_host(host: str) -> str:
    host = host.strip().rstrip("/").lower()
    for prefix in ("http://", "https://"):
        if host.startswith(prefix):
            return host[len(prefix):]
    return host


def _known_uids(hass: HomeAssistant, entry: ConfigEntry) -> set[str]:
    """Controller ids on the entry's devices, ignoring host-string fallbacks."""
    host = _normalise_host(entry.data[CONF_HOST])
    return {
        value
        for device in dr.async_entries_for_config_entry(
            dr.async_get(hass), entry.entry_id
        )
        for domain, value in device.identifiers
        if domain == DOMAIN and _normalise_host(value) != host
    }


_PASSWORD_SELECTOR = TextSelector(
    TextSelectorConfig(type=TextSelectorType.PASSWORD)
)


def connection_schema(username: str) -> vol.Schema:
    """Address and login form; a blank or missing password keeps the saved one."""
    return vol.Schema(
        {
            vol.Required(CONF_HOST): str,
            vol.Required(CONF_USERNAME, default=username): str,
            vol.Optional(CONF_PASSWORD): _PASSWORD_SELECTOR,
        }
    )


async def async_check_connection(
    hass: HomeAssistant,
    entry: ConfigEntry,
    host: str,
    username: str,
    password: str,
    require_same_device: bool = False,
) -> str | None:
    """Return an error key, or None if this login works at this address.

    require_same_device makes the controller ID check strict: the address must
    answer with an ID this entry already knows (used for unattended moves).
    """
    wanted = _normalise_host(host)
    if any(
        wanted in (
            _normalise_host(other.unique_id or ""),
            _normalise_host(other.data.get(CONF_HOST) or ""),
        )
        for other in hass.config_entries.async_entries(
            DOMAIN, include_ignore=False
        )
        if other.entry_id != entry.entry_id
    ):
        return "already_configured"

    client = EconetClient(
        host, username, password, async_get_clientsession(hass)
    )
    try:
        sys_params = await EconetApi(client).fetch_sys_params()
    except AuthError:
        return "invalid_auth"
    except (aiohttp.ClientError, OSError):
        return "cannot_connect"
    except Exception:
        _LOGGER.exception(
            "Unexpected error checking the ecoNET connection"
        )
        return "unknown"

    if sys_params is None:
        return "cannot_connect"

    known = _known_uids(hass, entry)
    new_uid = sys_params.get("uid")

    if require_same_device:
        if not known or not new_uid or new_uid not in known:
            return "wrong_device"
    elif known and new_uid and new_uid not in known:
        return "wrong_device"

    return None


@callback
def async_apply_connection(
    hass: HomeAssistant,
    entry: ConfigEntry,
    host: str,
    username: str,
    password: str,
) -> None:
    """Store the new connection and make sure the entry reloads exactly once."""
    was_loaded = entry.state is ConfigEntryState.LOADED

    hass.data.get(
        f"{DOMAIN}_connection_failures", {}
    ).pop(entry.entry_id, None)

    title = entry.title
    if title == f"EcoNet Grant ({entry.data[CONF_HOST]})":
        title = f"EcoNet Grant ({host})"

    changed = hass.config_entries.async_update_entry(
        entry,
        unique_id=host,
        title=title,
        data={
            **entry.data,
            CONF_HOST: host,
            CONF_USERNAME: username,
            CONF_PASSWORD: password,
        },
    )

    if not changed and was_loaded:
        return

    if not was_loaded:
        hass.config_entries.async_schedule_reload(entry.entry_id)


_FOLLOW_LOCKS = f"{DOMAIN}_follow_locks"


@callback
def follow_lock(
    hass: HomeAssistant, entry: ConfigEntry
) -> asyncio.Lock:
    """One move attempt per entry at a time (DHCP report or poll retry)."""
    return hass.data.setdefault(_FOLLOW_LOCKS, {}).setdefault(
        entry.entry_id, asyncio.Lock()
    )


async def async_follow_to_ip(
    hass: HomeAssistant,
    entry: ConfigEntry,
    ip: str,
) -> str:
    """Move the entry to ip if the controller really moved there.

    Returns "address_updated" on a move, otherwise the reason it did not move.
    The login goes to ip only after the saved address has failed once more and
    never while it still answers, and the controller ID must match exactly.
    """
    lock = follow_lock(hass, entry)

    if lock.locked():
        return "in_progress"

    async with lock:
        old = entry.data[CONF_HOST]

        if discovery.host_ip(old) is None:
            _LOGGER.debug(
                "ecoNET entry uses a host name (%s); not moving it",
                old,
            )
            return "not_ip_host"

        new_host = discovery.replace_host_ip(old, ip)

        if _normalise_host(new_host) == _normalise_host(old):
            return "already_configured"

        before = dict(entry.data)
        username = entry.data[CONF_USERNAME]
        password = entry.data[CONF_PASSWORD]

        at_old = await async_check_connection(
            hass,
            entry,
            old,
            username,
            password,
            require_same_device=True,
        )

        if at_old not in ("cannot_connect", "wrong_device"):
            if at_old is None or at_old == "invalid_auth":
                _LOGGER.info(
                    "ecoNET MAC reported at %s, but the controller still "
                    "answers at its current address; ignoring",
                    ip,
                )
                return "already_configured"
            return at_old

        error = await async_check_connection(
            hass,
            entry,
            new_host,
            username,
            password,
            require_same_device=True,
        )

        if error:
            return error

        if (
            hass.config_entries.async_get_entry(entry.entry_id) is not entry
            or dict(entry.data) != before
        ):
            return "entry_changed"

        async_apply_connection(
            hass, entry, new_host, username, password
        )

        persistent_notification.async_create(
            hass,
            f"The ecoNET controller moved from {old} to {new_host}. "
            "The integration now uses the new address. "
            "No heat-pump settings were changed.",
            title="EcoNet Grant - controller address changed",
            notification_id=(
                f"econet_grant_address_changed_{entry.entry_id}"
            ),
        )

        _LOGGER.warning(
            "ecoNET controller moved from %s to %s",
            old,
            new_host,
        )

        return "address_updated"


class EconetGrantConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for EcoNet Grant Aerona."""

    VERSION = 1

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Handle the initial user configuration step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            user_input = {**user_input, CONF_HOST: host}

            username = user_input[CONF_USERNAME]
            password = user_input[CONF_PASSWORD]

            session = async_get_clientsession(self.hass)
            client = EconetClient(
                host, username, password, session
            )
            api = EconetApi(client)

            try:
                if await api.test_connection():
                    await self.async_set_unique_id(host)
                    self._abort_if_unique_id_configured()

                    return self.async_create_entry(
                        title=f"EcoNet Grant ({host})",
                        data=user_input,
                        options={
                            CONF_SAFE_MODE: DEFAULT_SAFE_MODE,
                            CONF_PUSH_NOTIFICATIONS: (
                                DEFAULT_PUSH_NOTIFICATIONS
                            ),
                        },
                    )

                errors["base"] = "cannot_connect"

            except AuthError:
                errors["base"] = "invalid_auth"

            except Exception:
                _LOGGER.exception(
                    "Unexpected error during config flow"
                )
                errors["base"] = "unknown"

        return self.async_show_form(
            step_id="user",
            data_schema=USER_SCHEMA,
            errors=errors,
        )

    async def async_step_dhcp(
        self,
        discovery_info: DhcpServiceInfo,
    ) -> ConfigFlowResult:
        """The controller's MAC appeared at an address; follow it if it is really ours."""
        mac = dr.format_mac(discovery_info.macaddress)

        entry = next(
            (
                found
                for device in dr.async_get(self.hass).async_get_devices(
                    connections={(dr.CONNECTION_NETWORK_MAC, mac)}
                )
                if (
                    found := self.hass.config_entries.async_get_entry(
                        device.config_entry_id
                    )
                )
                and found.domain == DOMAIN
            ),
            None,
        )

        if entry is None:
            return self.async_abort(reason="not_econet_device")

        result = await async_follow_to_ip(
            self.hass, entry, discovery_info.ip
        )

        if result not in (
            "address_updated",
            "already_configured",
            "not_ip_host",
        ):
            _LOGGER.warning(
                "ecoNET MAC seen at %s but not switching yet: %s",
                discovery_info.ip,
                result,
            )

        return self.async_abort(reason=result)

    async def async_step_reconfigure(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Change the controller address and login; entities and history are kept."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            username = user_input[CONF_USERNAME].strip()
            password = (
                user_input.get(CONF_PASSWORD)
                or entry.data[CONF_PASSWORD]
            )

            error = await async_check_connection(
                self.hass, entry, host, username, password
            )

            if error is None:
                async_apply_connection(
                    self.hass, entry, host, username, password
                )
                return self.async_abort(
                    reason="reconfigure_successful"
                )

            errors["base"] = error

        suggested = {
            CONF_HOST: entry.data[CONF_HOST],
            CONF_USERNAME: entry.data[CONF_USERNAME],
        }

        if user_input is not None:
            suggested = {
                CONF_HOST: user_input[CONF_HOST],
                CONF_USERNAME: user_input[CONF_USERNAME],
            }

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                connection_schema(entry.data[CONF_USERNAME]),
                suggested,
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self,
        entry_data: Mapping[str, Any],
    ) -> ConfigFlowResult:
        """The controller rejected the saved login."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            host = entry.data[CONF_HOST]
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]

            error = await async_check_connection(
                self.hass, entry, host, username, password
            )

            if error is None:
                async_apply_connection(
                    self.hass, entry, host, username, password
                )
                return self.async_abort(reason="reauth_successful")

            errors["base"] = error

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required(CONF_USERNAME): str,
                        vol.Required(
                            CONF_PASSWORD
                        ): _PASSWORD_SELECTOR,
                    }
                ),
                {CONF_USERNAME: entry.data[CONF_USERNAME]},
            ),
            description_placeholders={
                "host": entry.data[CONF_HOST]
            },
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> OptionsFlow:
        return EconetGrantOptionsFlow(config_entry)


class EconetGrantOptionsFlow(OptionsFlow):
    """Handle options for EcoNet Grant Aerona."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._config_entry = config_entry

    async def async_step_init(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Manage integration options and optional EcoNET24 credentials."""
        options = self._config_entry.options

        if user_input is not None:
            updated_options = {
                **options,
                **user_input,
            }

            cloud_username = (
                user_input.get(CONF_CLOUD_USERNAME) or ""
            ).strip()
            cloud_password = (
                user_input.get(CONF_CLOUD_PASSWORD) or ""
            )

            saved_cloud_username = (
                options.get(CONF_CLOUD_USERNAME) or ""
            )
            saved_cloud_password = (
                options.get(CONF_CLOUD_PASSWORD) or ""
            )

            if not cloud_username:
                # An empty username explicitly disables cloud access.
                updated_options.pop(CONF_CLOUD_USERNAME, None)
                updated_options.pop(CONF_CLOUD_PASSWORD, None)

            else:
                if (
                    cloud_username != saved_cloud_username
                    and not cloud_password
                ):
                    return self.async_show_form(
                        step_id="init",
                        data_schema=self._options_schema(options),
                        errors={
                            "base": "cloud_password_required"
                        },
                    )

                updated_options[CONF_CLOUD_USERNAME] = cloud_username
                updated_options[CONF_CLOUD_PASSWORD] = (
                    cloud_password or saved_cloud_password
                )

            return self.async_create_entry(
                title="",
                data=updated_options,
            )

        return self.async_show_form(
            step_id="init",
            data_schema=self._options_schema(options),
        )

    @staticmethod
    def _options_schema(options: Mapping[str, Any]) -> vol.Schema:
        """Build the options form without pre-filling any passwords."""
        return vol.Schema(
            {
                vol.Required(
                    CONF_SAFE_MODE,
                    default=options.get(
                        CONF_SAFE_MODE, DEFAULT_SAFE_MODE
                    ),
                ): bool,
                vol.Required(
                    CONF_PUSH_NOTIFICATIONS,
                    default=options.get(
                        CONF_PUSH_NOTIFICATIONS,
                        DEFAULT_PUSH_NOTIFICATIONS,
                    ),
                ): bool,
                vol.Required(
                    CONF_AUTO_REVERT,
                    default=options.get(
                        CONF_AUTO_REVERT, DEFAULT_AUTO_REVERT
                    ),
                ): bool,
                vol.Optional(
                    CONF_REVERT_NOTIFY_SERVICE,
                    default=options.get(
                        CONF_REVERT_NOTIFY_SERVICE, ""
                    ),
                ): vol.All(
                    str,
                    vol.Match(r"^(?:mobile_app_[a-z0-9_]+)?$"),
                ),
                vol.Optional(
                    CONF_SLOW_POLL_INTERVAL,
                    default=options.get(
                        CONF_SLOW_POLL_INTERVAL,
                        DEFAULT_SLOW_POLL_MINUTES,
                    ),
                ): vol.All(
                    int,
                    vol.Range(
                        min=MIN_SLOW_POLL_MINUTES,
                        max=MAX_SLOW_POLL_MINUTES,
                    ),
                ),
                vol.Optional(
                    CONF_RETENTION_DAYS,
                    default=options.get(
                        CONF_RETENTION_DAYS,
                        DATA_RETENTION_DAYS,
                    ),
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=30, max=7300),
                ),
                vol.Optional(
                    CONF_CLOUD_USERNAME,
                    default=options.get(
                        CONF_CLOUD_USERNAME, ""
                    ),
                ): str,
                vol.Optional(
                    CONF_CLOUD_PASSWORD,
                ): _PASSWORD_SELECTOR,
            }
        )
