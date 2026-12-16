
"""Settings backup and restore for EcoNet Grant Aerona.

Snapshots all editable parameters to JSON files in the HA config directory.
Supports multiple named snapshots (e.g. "Default", "Guest Mode").
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from homeassistant.components.persistent_notification import (
    async_create as pn_async_create,
    async_dismiss as pn_async_dismiss,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .api import EconetApi
from .const import (
    DOMAIN,
    SELECT_PARAMETER_ALIASES,
    SIGNAL_SNAPSHOT_SAVED,
    SNAPSHOT_DIR_NAME,
    VOLATILE_PARAMETERS,
)

_LOGGER = logging.getLogger(__name__)

BACKUP_NOTIFICATION_ID = f"{DOMAIN}_backup_result"
RESTORE_NOTIFICATION_ID = f"{DOMAIN}_restore_result"
RESTORE_PREVIEW_ID = f"{DOMAIN}_restore_preview"


def _snapshot_dir(hass: HomeAssistant) -> Path:
    """Return the snapshot directory, creating it if needed."""
    path = Path(hass.config.config_dir) / SNAPSHOT_DIR_NAME
    path.mkdir(exist_ok=True)
    return path


def snapshot_path(hass: HomeAssistant, name: str) -> Path:
    """Path of a named snapshot; the name is sanitised to a safe file name."""
    safe_name = "".join(c if c.isalnum() or c in "._-" else "_" for c in name)
    return _snapshot_dir(hass) / f"{safe_name}.json"


def _notify_backup(hass: HomeAssistant, title: str, message: str) -> None:
    pn_async_create(
        hass,
        message=message,
        title=f"EcoNet Grant - {title}",
        notification_id=BACKUP_NOTIFICATION_ID,
    )


def _canonical_parameter_name(name: str) -> str:
    """Return the logical setting name for a controller parameter alias."""
    for canonical, aliases in SELECT_PARAMETER_ALIASES.items():
        if name in aliases:
            return canonical
    return name


def _parameter_aliases(name: str) -> tuple[str, ...]:
    """Return all known controller names for a logical setting."""
    canonical = _canonical_parameter_name(name)
    aliases = SELECT_PARAMETER_ALIASES.get(canonical)
    return aliases or (name,)


def _find_current_parameter(
    current_data: dict[str, Any],
    saved_index: str,
    saved_name: str,
) -> tuple[str, str, dict[str, Any]] | None:
    """Find the current parameter, handling controller-specific selector aliases.

    Ordinary settings retain their original index-based matching.
    The heat-pump mode selector is matched by its actual parameter name because
    older and newer controllers may expose different names and indices.
    """
    canonical_name = _canonical_parameter_name(saved_name)

    if canonical_name in SELECT_PARAMETER_ALIASES:
        aliases = set(_parameter_aliases(saved_name))
        matches = [
            (str(index), param.get("name"), param)
            for index, param in current_data.items()
            if isinstance(param, dict)
            and param.get("name") in aliases
            and param.get("edit") is True
        ]

        # Never guess if the controller reports zero or multiple matches.
        if len(matches) != 1:
            if matches:
                _LOGGER.warning(
                    "Cannot safely match snapshot parameter %s: "
                    "controller reports multiple aliases",
                    saved_name,
                )
            else:
                _LOGGER.warning(
                    "Cannot restore snapshot parameter %s: "
                    "no matching editable controller parameter was found",
                    saved_name,
                )
            return None

        index, current_name, param = matches[0]
        return index, current_name, param

    current = current_data.get(saved_index)
    if not isinstance(current, dict):
        return None

    return saved_index, current.get("name", saved_name), current


def _notify_restore(hass: HomeAssistant, title: str, message: str) -> None:
    """Every restore outcome is visible; a restore must never finish silently."""
    pn_async_dismiss(hass, RESTORE_PREVIEW_ID)
    pn_async_create(
        hass,
        message=message,
        title=f"EcoNet Grant - {title}",
        notification_id=RESTORE_NOTIFICATION_ID,
    )


async def async_backup_settings(
    hass: HomeAssistant,
    api: EconetApi,
    snapshot_name: str = "Default",
) -> bool:
    """Save all current editParams values to a named snapshot file."""
    _notify_backup(
        hass,
        "Backup In Progress",
        f"Backing up **'{snapshot_name}'** settings...",
    )

    edit_params = await api.fetch_edit_params()
    if edit_params is None:
        _LOGGER.error("Cannot backup: editParams fetch failed")
        _notify_backup(
            hass,
            "Backup Failed",
            "Backup failed: could not fetch editParams from the device.",
        )
        return False

    data = edit_params.get("data", {})
    if not data:
        _LOGGER.error("Cannot backup: editParams.data is empty")
        _notify_backup(
            hass,
            "Backup Failed",
            "Backup failed: editParams data was empty.",
        )
        return False

    snapshot = {
        "snapshot_name": snapshot_name,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "editableParamsVer": edit_params.get("editableParamsVer"),
        "parameters": {},
    }

    for index, param in data.items():
        if isinstance(param, dict) and param.get("edit", False):
            snapshot["parameters"][index] = {
                "name": param.get("name"),
                "value": param.get("value"),
                "minv": param.get("minv"),
                "maxv": param.get("maxv"),
            }

    param_count = len(snapshot["parameters"])
    path = snapshot_path(hass, snapshot_name)
    path.write_text(json.dumps(snapshot, indent=2))

    _LOGGER.info(
        "Saved snapshot '%s' with %d parameters to %s",
        snapshot_name,
        param_count,
        path,
    )

    async_dispatcher_send(hass, SIGNAL_SNAPSHOT_SAVED, snapshot_name)
    _notify_backup(
        hass,
        "Backup Complete",
        f"Backup **'{snapshot_name}'** completed successfully.\n\n"
        f"**{param_count}** editable parameters saved to `{path.name}`.",
    )
    return True


async def async_restore_settings(
    hass: HomeAssistant,
    api: EconetApi,
    snapshot_name: str = "Default",
    safe_mode: bool = True,
    before_first_write: Callable[[], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    """Restore settings from a named snapshot.

    In safe mode, generates a report but does NOT write to the device.
    ``before_first_write`` runs once, only when a real write is about to be sent.
    """
    path = snapshot_path(hass, snapshot_name)
    if not path.exists():
        msg = f"Snapshot '{snapshot_name}' not found at {path}"
        _LOGGER.error(msg)
        _notify_restore(
            hass,
            "Restore Not Possible",
            f"No '{snapshot_name}' snapshot has been saved yet. "
            "Take a snapshot first. Nothing was changed.",
        )
        return {"success": False, "error": msg}

    try:
        saved_params = json.loads(path.read_text()).get("parameters", {})
    except (OSError, ValueError, AttributeError):
        _LOGGER.exception(
            "Restore '%s': snapshot file unreadable",
            snapshot_name,
        )
        _notify_restore(
            hass,
            "Restore Not Possible",
            f"The '{snapshot_name}' snapshot file is unreadable. "
            "Take a new snapshot. Nothing was changed.",
        )
        return {
            "success": False,
            "error": f"Snapshot '{snapshot_name}' unreadable",
        }

    try:
        current_edit = await api.fetch_edit_params()
    except Exception:
        _LOGGER.exception(
            "Restore '%s': could not read current editParams",
            snapshot_name,
        )
        current_edit = None

    if current_edit is None:
        _notify_restore(
            hass,
            "Restore Failed",
            "Could not read the current settings from the heat pump. "
            "Nothing was changed.",
        )
        return {"success": False, "error": "Cannot fetch current editParams"}

    current_data = current_edit.get("data", {})

    to_restore: list[dict[str, Any]] = []

    for saved_index, saved in saved_params.items():
        if not isinstance(saved, dict):
            continue

        saved_name = saved.get("name")
        if not isinstance(saved_name, str):
            continue

        if saved_name in VOLATILE_PARAMETERS:
            # Values the controller changes by itself are never restored.
            continue

        match = _find_current_parameter(
            current_data,
            saved_index,
            saved_name,
        )
        if match is None:
            continue

        current_index, current_name, current = match
        current_value = current.get("value")
        saved_value = saved.get("value")

        if current_value != saved_value:
            to_restore.append({
                "index": current_index,
                "name": current_name,
                "current_value": current_value,
                "restore_value": saved_value,
            })

    if not to_restore:
        _LOGGER.info(
            "Restore '%s': all matching parameters already match snapshot",
            snapshot_name,
        )
        _notify_restore(
            hass,
            "Nothing to Restore",
            f"All matching settings already match the '{snapshot_name}' "
            "snapshot, or no safe matching parameters were found. "
            "Nothing was changed.",
        )
        return {"success": True, "changes": 0, "details": []}

    if safe_mode:
        report_lines = [
            f"SAFE MODE: Would restore {len(to_restore)} parameter(s) "
            f"from '{snapshot_name}':\n"
        ]

        for item in to_restore:
            report_lines.append(
                f"  {item['name']} (idx {item['index']}): "
                f"{item['current_value']} -> {item['restore_value']}"
            )

        report = "\n".join(report_lines)
        _LOGGER.warning(report)
        pn_async_create(
            hass,
            message=report,
            title="EcoNet Grant - Restore Preview (Safe Mode)",
            notification_id=RESTORE_PREVIEW_ID,
        )
        return {
            "success": True,
            "safe_mode": True,
            "changes": len(to_restore),
            "details": to_restore,
        }

    if before_first_write is not None:
        await before_first_write()

    successes = 0
    failures = 0
    lines: list[str] = []

    for item in to_restore:
        try:
            # Use the parameter name currently exposed by the controller.
            ok = await api.set_param(item["name"], item["restore_value"])
        except Exception:
            _LOGGER.exception(
                "Error restoring %s (idx %s)",
                item["name"],
                item["index"],
            )
            ok = False

        if ok:
            successes += 1
        else:
            failures += 1
            _LOGGER.error(
                "Failed to restore %s (idx %s)",
                item["name"],
                item["index"],
            )

        lines.append(
            f"- {item['name']}: {item['current_value']} -> "
            f"{item['restore_value']}"
            + ("" if ok else " (**failed**)")
        )

    _LOGGER.info(
        "Restore '%s' complete: %d succeeded, %d failed",
        snapshot_name,
        successes,
        failures,
    )

    summary = f"Restored {successes} parameter(s) from '{snapshot_name}'"
    if failures:
        summary += (
            f"; **{failures} failed** -- check the controller before retrying"
        )

    _notify_restore(
        hass,
        "Restore Failed" if failures else "Restore Complete",
        summary + ".\n\n" + "\n".join(lines),
    )

    return {
        "success": failures == 0,
        "changes": successes,
        "failures": failures,
        "details": to_restore,
    }


def get_snapshot_info(
    hass: HomeAssistant,
    name: str = "Default",
) -> dict[str, Any] | None:
    """Return metadata about a named snapshot, or None if it doesn't exist.

    Falls back to the file modification time if the snapshot was created
    before the ``created_at`` field was added.
    """
    path = snapshot_path(hass, name)
    if not path.exists():
        return None

    try:
        data = json.loads(path.read_text())
        created_at = data.get("created_at")

        if not created_at:
            mtime = path.stat().st_mtime
            created_at = datetime.fromtimestamp(
                mtime,
                tz=timezone.utc,
            ).isoformat(timespec="seconds")

        return {
            "created_at": created_at,
            "param_count": len(data.get("parameters", {})),
            "snapshot_name": data.get("snapshot_name", name),
        }

    except (json.JSONDecodeError, OSError):
        return None
