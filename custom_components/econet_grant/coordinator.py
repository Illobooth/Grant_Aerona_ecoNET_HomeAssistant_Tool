
"""Data update coordinators for EcoNet Grant Aerona.

Fast: regParams (live readings and settings version counters), every 5 min.
Slow: editParams + sysParams (settings), at the configured fallback interval.
Cloud: EcoNET24 read-only performance readings, every 5 min.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
from time import monotonic
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .api import AuthError, EconetApi
from .cloud_api import (
    EcoNetCloudApi,
    EcoNetCloudError,
)
from .const import (
    CONF_SLOW_POLL_INTERVAL,
    COORDINATOR_TIMEOUT,
    DEFAULT_SLOW_POLL_MINUTES,
    DOMAIN,
    FAST_POLL_INTERVAL,
)
from .follow import async_schedule_follow_retry
from .repairs import async_report_failure, async_report_success

_LOGGER = logging.getLogger(__name__)

_ENERGY_TARGET_IDS = {"1324", "1325", "1326", "1327", "1328", "1329"}


def _log_energy_registry(section_name: str, section: Any) -> None:
    """Log a concise summary of target IDs in a registry section."""

    if not isinstance(section, dict):
        _LOGGER.warning(
            "EcoNET energy diagnostic %s: unexpected type %s",
            section_name,
            type(section).__name__,
        )
        return

    found = []
    missing = []

    for param_id in sorted(_ENERGY_TARGET_IDS, key=int):
        if param_id in section or int(param_id) in section:
            found.append(param_id)
        else:
            missing.append(param_id)

    _LOGGER.warning(
        "EcoNET energy diagnostic %s: found=%s missing=%s total_entries=%s",
        section_name,
        found,
        missing,
        len(section),
    )


def _log_energy_curr_numbers(curr_numbers: Any) -> None:
    """Log names mapped to target IDs in regParams.currNumbers."""

    if not isinstance(curr_numbers, dict):
        _LOGGER.warning(
            "EcoNET energy diagnostic currNumbers: unexpected type %s",
            type(curr_numbers).__name__,
        )
        return

    matches = []

    for name, param_id in curr_numbers.items():
        if str(param_id) in _ENERGY_TARGET_IDS:
            matches.append({
                "id": str(param_id),
                "name": str(name),
            })

    _LOGGER.warning(
        "EcoNET energy diagnostic currNumbers: matches=%s total_entries=%s",
        matches,
        len(curr_numbers),
    )


class _EconetCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Shared timeout and error mapping."""

    label = ""

    def __init__(
        self,
        hass: HomeAssistant,
        api: EconetApi,
        entry: ConfigEntry,
        name: str,
        update_interval: timedelta,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{name}",
            update_interval=update_interval,
        )
        self.api = api
        self._entry = entry

    async def _async_fetch(self) -> dict[str, Any]:
        raise NotImplementedError

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            async with asyncio.timeout(COORDINATOR_TIMEOUT):
                return await self._async_fetch()
        except AuthError as err:
            raise ConfigEntryAuthFailed from err
        except UpdateFailed:
            raise
        except Exception as err:
            raise UpdateFailed(f"Error fetching {self.label}: {err}") from err


class EconetFastCoordinator(_EconetCoordinator):
    """Polls regParams for live readings."""

    label = "regParams"

    def __init__(
        self,
        hass: HomeAssistant,
        api: EconetApi,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(
            hass,
            api,
            entry,
            "fast",
            timedelta(seconds=FAST_POLL_INTERVAL),
        )

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            data = await super()._async_update_data()
        except ConfigEntryAuthFailed:
            async_report_success(self.hass, self._entry)
            raise
        except UpdateFailed:
            async_report_failure(self.hass, self._entry)
            async_schedule_follow_retry(self.hass, self._entry)
            raise

        async_report_success(self.hass, self._entry)
        return data

    async def _async_fetch(self) -> dict[str, Any]:
        reg_params = await self.api.fetch_reg_params()

        if reg_params is None:
            raise UpdateFailed("regParams returned None")

        curr = reg_params.get("curr", {})
        if not curr:
            raise UpdateFailed("regParams.curr is empty")

        # TEMPORARY READ-ONLY DIAGNOSTIC.
        _log_energy_curr_numbers(reg_params.get("currNumbers", {}))

        return {
            "curr": curr,
            "currUnits": reg_params.get("currUnits", {}),
            "settingsVer": reg_params.get("settingsVer"),
            "editableParamsVer": reg_params.get("editableParamsVer"),
            "schedulesVer": reg_params.get("schedulesVer"),
            "tilesParams": reg_params.get("tilesParams", []),
            "schemaParams": reg_params.get("schemaParams", {}),
        }


class EconetSlowCoordinator(_EconetCoordinator):
    """Polls editParams and sysParams."""

    label = "slow data"

    def __init__(
        self,
        hass: HomeAssistant,
        api: EconetApi,
        entry: ConfigEntry,
    ) -> None:
        minutes = entry.options.get(
            CONF_SLOW_POLL_INTERVAL,
            DEFAULT_SLOW_POLL_MINUTES,
        )
        super().__init__(
            hass,
            api,
            entry,
            "slow",
            timedelta(minutes=minutes),
        )
        self.data_started_at = 0.0

    async def _async_fetch(self) -> dict[str, Any]:
        _LOGGER.debug("EcoNET slow coordinator fetch started")

        started = monotonic()

        edit_params, sys_params = await asyncio.gather(
            self.api.fetch_edit_params(),
            self.api.fetch_sys_params(),
        )

        if edit_params is None:
            raise UpdateFailed("editParams returned None")

        if sys_params is None:
            raise UpdateFailed("sysParams returned None")

        # TEMPORARY READ-ONLY ENERGY DIAGNOSTICS.
        _log_energy_registry("data", edit_params.get("data"))
        _log_energy_registry(
            "informationParams",
            edit_params.get("informationParams"),
        )

        self.data_started_at = started

        return {
            "editParams": edit_params,
            "sysParams": sys_params,
        }


class EconetCloudCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls EcoNET24 for read-only performance parameters.

    Cloud errors affect only this coordinator. They do not trigger local
    config-entry reauthentication or prevent local sensors from updating.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        api: EcoNetCloudApi,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_cloud",
            update_interval=timedelta(seconds=FAST_POLL_INTERVAL),
        )
        self.api = api

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch the latest cloud parameter values."""
        try:
            async with asyncio.timeout(COORDINATOR_TIMEOUT):
                parameters = await self.api.async_get_parameters()

            if not parameters:
                raise UpdateFailed("EcoNET24 returned no performance parameters")

            return parameters

        except EcoNetCloudError as err:
            # Deliberately do not raise ConfigEntryAuthFailed here:
            # cloud authentication must not disable the local integration.
            raise UpdateFailed(f"EcoNET24 cloud update failed: {err}") from err

        except TimeoutError as err:
            raise UpdateFailed("EcoNET24 cloud request timed out") from err

        except UpdateFailed:
            raise

        except Exception as err:
            _LOGGER.debug("Unexpected EcoNET24 cloud polling error", exc_info=True)
            raise UpdateFailed("Unexpected EcoNET24 cloud polling error") from err
