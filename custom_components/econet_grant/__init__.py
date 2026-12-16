
"""EcoNet Grant Aerona integration for Home Assistant.

The integration reports setting changes. Manual Revert needs an explicit owner
tap. The opt-in Auto-revert option (off by default) puts protected settings
changed outside Home Assistant back to the Default snapshot.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import aiohttp

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import (
    async_create_clientsession,
    async_get_clientsession,
)

from . import discovery, outage_alert
from .api import AuthError, EconetApi, make_api
from .auto_revert import AutoRevert
from .change_detector import ChangeDetector
from .cloud_api import EcoNetCloudApi
from .const import (
    CONF_CLOUD_PASSWORD,
    CONF_CLOUD_USERNAME,
    CONF_HOST,
    CONF_PASSWORD,
    CONF_RETENTION_DAYS,
    CONF_USERNAME,
    DATA_RETENTION_DAYS,
    DATABASE_FILENAME,
    DOMAIN,
)
from .coordinator import (
    EconetCloudCoordinator,
    EconetFastCoordinator,
    EconetSlowCoordinator,
)
from .database import EconetDatabase
from .entity import EconetConfigEntry, EconetRuntimeData
from .follow import async_schedule_follow_retry
from .repairs import async_report_failure, async_report_success, issue_id
from .revert import RevertActions
from .services import async_register_services

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.BUTTON,
]

VERSION_KEYS = ("settingsVer", "editableParamsVer", "schedulesVer")


async def async_setup_entry(hass: HomeAssistant, entry: EconetConfigEntry) -> bool:
    await outage_alert.async_load(hass)
    api = await _async_connect(hass, entry)

    fast = EconetFastCoordinator(hass, api, entry)
    slow = EconetSlowCoordinator(hass, api, entry)
    await fast.async_config_entry_first_refresh()
    await slow.async_config_entry_first_refresh()

    # EcoNET24 is optional. Keep it separate from the local controller
    # connection so cloud authentication or availability cannot interrupt
    # the existing local integration.
    cloud_coordinator: EconetCloudCoordinator | None = None
    cloud_username = entry.options.get(CONF_CLOUD_USERNAME)
    cloud_password = entry.options.get(CONF_CLOUD_PASSWORD)

    if cloud_username and cloud_password:
        if api.uid:
            try:
                cloud_session = async_create_clientsession(
                    hass,
                    cookie_jar=aiohttp.CookieJar(),
                )
                cloud_api = EcoNetCloudApi(
                    cloud_session,
                    cloud_username,
                    cloud_password,
                    api.uid,
                )
                cloud_coordinator = EconetCloudCoordinator(
                    hass,
                    cloud_api,
                    entry,
                )
                _LOGGER.debug("EcoNET24 cloud performance sensors enabled")
            except Exception:
                # A problem creating the optional cloud client must not
                # prevent the local integration from loading.
                _LOGGER.exception("Could not initialise the EcoNET24 cloud client")
                cloud_coordinator = None
        else:
            _LOGGER.warning(
                "EcoNET24 cloud sensors were not enabled because the "
                "local controller did not provide a device UID"
            )
    else:
        _LOGGER.debug(
            "EcoNET24 cloud sensors are disabled because cloud credentials "
            "have not both been configured"
        )

    db = EconetDatabase(Path(hass.config.config_dir) / DATABASE_FILENAME)
    await db.async_setup(hass)
    await db.async_purge_old_data(
        hass, entry.options.get(CONF_RETENTION_DAYS, DATA_RETENTION_DAYS)
    )

    change_detector = ChangeDetector(hass, entry)
    revert_actions = RevertActions(hass, entry, api, db, change_detector)
    auto_revert = AutoRevert(hass, entry, api, db, change_detector)
    await auto_revert.async_load()
    entry.async_on_unload(auto_revert.close)
    revert_actions.auto_revert = auto_revert

    data = EconetRuntimeData(
        api,
        fast,
        slow,
        db,
        change_detector,
        revert_actions,
        auto_revert,
        cloud_coordinator=cloud_coordinator,
    )

    await _async_record_baseline(hass, data)
    entry.async_on_unload(fast.async_add_listener(_fast_update_listener(hass, data)))
    entry.async_on_unload(slow.async_add_listener(_slow_update_listener(hass, data)))
    entry.runtime_data = data

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Start the optional cloud refresh in the background. Its first request
    # must not delay setup of the local integration.
    if cloud_coordinator is not None:
        entry.async_create_background_task(
            hass,
            cloud_coordinator.async_refresh(),
            "econet_grant_cloud_initial_refresh",
        )

    entry.async_create_background_task(
        hass,
        discovery.async_register_controller_mac(hass, entry, api),
        "econet_grant_register_mac",
    )
    revert_actions.start()
    entry.async_on_unload(revert_actions.close)
    async_register_services(hass)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EconetConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: EconetConfigEntry) -> None:
    hass.data.get(f"{DOMAIN}_connection_failures", {}).pop(entry.entry_id, None)
    hass.data.get(f"{DOMAIN}_follow_locks", {}).pop(entry.entry_id, None)
    hass.data.get(f"{DOMAIN}_follow_logged", {}).pop(entry.entry_id, None)
    outage_alert.async_forget(hass, entry)
    ir.async_delete_issue(hass, DOMAIN, issue_id(entry))


async def _async_options_updated(hass: HomeAssistant, entry: EconetConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def _async_connect(hass: HomeAssistant, entry: EconetConfigEntry) -> EconetApi:
    host = entry.data[CONF_HOST]
    try:
        api = await make_api(
            async_get_clientsession(hass),
            host,
            entry.data[CONF_USERNAME],
            entry.data[CONF_PASSWORD],
        )
    except AuthError as err:
        async_report_success(hass, entry)
        raise ConfigEntryAuthFailed("Invalid credentials") from err
    except Exception as err:
        async_report_failure(hass, entry)
        async_schedule_follow_retry(hass, entry)
        raise ConfigEntryNotReady(f"Cannot connect to {host}") from err
    async_report_success(hass, entry)
    return api


async def _async_record_baseline(hass: HomeAssistant, data: EconetRuntimeData) -> None:
    fast_data, slow_data = data.fast_coordinator.data, data.slow_coordinator.data
    if slow_data:
        edit_params = slow_data.get("editParams", {})
        data.change_detector.process_edit_params(edit_params)
        data.change_detector.process_sys_params(slow_data.get("sysParams", {}))
        data.revert_actions.observe(edit_params, [])
    if fast_data:
        await data.database.async_record_readings(hass, fast_data)
    if slow_data:
        if edit_params := slow_data.get("editParams", {}):
            await data.database.async_record_settings(hass, edit_params)
        if sys_params := slow_data.get("sysParams", {}):
            await data.database.async_record_sys_params(hass, sys_params)


def _fast_update_listener(hass: HomeAssistant, data: EconetRuntimeData):
    fast, slow = data.fast_coordinator, data.slow_coordinator
    last: dict[str, Any] = {key: (fast.data or {}).get(key) for key in VERSION_KEYS}

    @callback
    def _on_fast_update() -> None:
        if fast.data is None:
            return
        hass.async_create_task(data.database.async_record_readings(hass, fast.data))
        changed = False
        for key in VERSION_KEYS:
            new = fast.data.get(key)
            if new is not None and new != last[key]:
                _LOGGER.info(
                    "%s changed: %s -> %s, refreshing settings",
                    key,
                    last[key],
                    new,
                )
                last[key] = new
                changed = True
        if changed:
            hass.async_create_task(slow.async_request_refresh())

    return _on_fast_update


def _slow_update_listener(hass: HomeAssistant, data: EconetRuntimeData):
    slow, db, detector = data.slow_coordinator, data.database, data.change_detector

    @callback
    def _on_slow_update() -> None:
        if slow.data is None:
            _LOGGER.debug("Slow coordinator update: data is None, skipping")
            return
        edit_params = slow.data.get("editParams", {})
        sys_params = slow.data.get("sysParams", {})

        try:
            changes = detector.process_edit_params(edit_params)
            data.revert_actions.observe(edit_params, changes)
            if data.auto_revert is not None:
                hass.async_create_task(
                    data.auto_revert.async_observe(edit_params, slow.data_started_at)
                )
            for change in changes:
                source = change.get("source", "external")
                hass.async_create_task(db.async_log_change(hass, change, source))
        except Exception:
            _LOGGER.exception("Error in editParams change detection")

        try:
            for change in detector.process_sys_params(sys_params):
                source = change.pop("source", "external")
                hass.async_create_task(db.async_log_change(hass, change, source))
        except Exception:
            _LOGGER.exception("Error in sysParams change detection")

        hass.async_create_task(db.async_record_settings(hass, edit_params))
        if sys_params:
            hass.async_create_task(db.async_record_sys_params(hass, sys_params))

    return _on_slow_update
