
"""REST API client for the ecoNET device."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
import logging
import time
from typing import Any

from aiohttp import ClientSession, ClientTimeout

from .const import (
    API_BASE_PATH,
    API_EDIT_PARAMS,
    API_MAX_RETRIES,
    API_NEW_PARAM,
    API_REG_PARAMS,
    API_SYS_PARAMS,
    API_TIMEOUT,
    MIN_REQUEST_GAP,
)

_LOGGER = logging.getLogger(__name__)


class AuthError(Exception):
    """Raised when authentication fails (HTTP 401)."""


class WriteCancelled(Exception):
    """An authorise guard refused a request; nothing was sent. Never retried."""


Authorise = Callable[[], bool]


class EconetClient:
    """Low-level HTTP client for the ecoNET device REST API."""

    def __init__(
        self,
        host: str,
        username: str,
        password: str,
        session: ClientSession,
    ) -> None:
        if not host.startswith(("http://", "https://")):
            host = f"http://{host}"
        self._host = host.rstrip("/")
        self._session = session
        token = base64.b64encode(
            f"{username}:{password}".encode("latin1")
        ).decode()
        self._headers = {"Authorization": f"Basic {token}"}
        self._timeout = ClientTimeout(total=API_TIMEOUT)
        self._request_lock = asyncio.Lock()
        self._last_request_at: float = 0.0

    @property
    def host(self) -> str:
        return self._host

    def _url(self, endpoint: str) -> str:
        return f"{self._host}{API_BASE_PATH}/{endpoint}"

    async def _throttled_get(
        self,
        url: str,
        params: dict[str, str] | None = None,
        authorise: Authorise | None = None,
    ) -> tuple[int, dict[str, Any] | None]:
        """Execute a single GET, serialized and throttled."""
        async with self._request_lock:
            gap = MIN_REQUEST_GAP - (
                time.monotonic() - self._last_request_at
            )
            if gap > 0:
                await asyncio.sleep(gap)

            if authorise is not None and not authorise():
                raise WriteCancelled(url)

            try:
                kwargs: dict[str, Any] = {
                    "headers": self._headers,
                    "timeout": self._timeout,
                }
                if params:
                    kwargs["params"] = params

                async with self._session.get(url, **kwargs) as resp:
                    if resp.status == 401:
                        raise AuthError(f"Unauthorized: {url}")
                    if resp.status != 200:
                        return resp.status, None
                    return resp.status, await resp.json()
            finally:
                self._last_request_at = time.monotonic()

    async def get(
        self,
        endpoint: str,
        params: dict[str, str] | None = None,
        authorise: Authorise | None = None,
    ) -> dict[str, Any] | None:
        """GET an endpoint, retrying only on timeout."""
        url = self._url(endpoint)

        for attempt in range(1, API_MAX_RETRIES + 1):
            try:
                status, data = await self._throttled_get(
                    url, params, authorise
                )
            except asyncio.TimeoutError:
                _LOGGER.warning(
                    "Timeout fetching %s (attempt %d/%d)",
                    url,
                    attempt,
                    API_MAX_RETRIES,
                )
                continue

            if data is None:
                _LOGGER.warning(
                    "HTTP %s from %s (attempt %d/%d)",
                    status,
                    url,
                    attempt,
                    API_MAX_RETRIES,
                )
            return data

        _LOGGER.error(
            "Failed to fetch %s after %d attempts",
            url,
            API_MAX_RETRIES,
        )
        return None


class EconetApi:
    """High-level API for reading and writing ecoNET parameters."""

    def __init__(self, client: EconetClient) -> None:
        self._client = client
        self._uid: str | None = None
        self._controller_id: str | None = None
        self._sw_version: str | None = None

    @property
    def host(self) -> str:
        return self._client.host

    @property
    def uid(self) -> str | None:
        return self._uid

    @property
    def controller_id(self) -> str | None:
        return self._controller_id

    @property
    def sw_version(self) -> str | None:
        return self._sw_version

    async def async_init(self) -> None:
        """Fetch system params to populate device identity."""
        sys_params = await self.fetch_sys_params()
        if sys_params:
            self._uid = sys_params.get("uid")
            self._controller_id = sys_params.get("controllerID")
            self._sw_version = sys_params.get("softVer")

    # --- Read endpoints ---

    async def fetch_reg_params(self) -> dict[str, Any] | None:
        """Fetch live readings."""
        return await self._client.get(API_REG_PARAMS)

    async def fetch_reg_params_data(self) -> dict[str, Any] | None:
        """TEMPORARY: probe the read-only regParamsData endpoint."""
        return await self._client.get("regParamsData")

    async def fetch_edit_params(
        self,
        authorise: Authorise | None = None,
    ) -> dict[str, Any] | None:
        """Fetch all editable parameters with min/max/value."""
        if authorise is None:
            return await self._client.get(API_EDIT_PARAMS)
        return await self._client.get(
            API_EDIT_PARAMS,
            authorise=authorise,
        )

    async def fetch_sys_params(self) -> dict[str, Any] | None:
        """Fetch system info."""
        return await self._client.get(API_SYS_PARAMS)

    # --- Write endpoints ---

    async def set_param(
        self,
        param_name: str,
        value: float | int,
        authorise: Authorise | None = None,
    ) -> bool:
        """Set a parameter via /econet/newParam."""
        params = {
            "newParamName": param_name,
            "newParamValue": str(value),
        }
        if authorise is None:
            data = await self._client.get(API_NEW_PARAM, params)
        else:
            data = await self._client.get(
                API_NEW_PARAM,
                params,
                authorise=authorise,
            )
        return _check_write_result(
            data,
            param_name,
            value,
            expected_name=param_name,
        )

    async def test_connection(self) -> bool:
        """Quick connectivity and auth check."""
        try:
            data = await self.fetch_sys_params()
            return data is not None
        except AuthError:
            return False


def _check_write_result(
    data: dict | None,
    label: str,
    value: Any,
    *,
    expected_name: str | None = None,
) -> bool:
    """Validate an API acknowledgement."""
    if not isinstance(data, dict) or data.get("result") != "OK":
        _LOGGER.error(
            "Failed to set %s = %s, response: %s",
            label,
            value,
            data,
        )
        return False

    if (
        expected_name is not None
        and "paramName" in data
        and data["paramName"] != expected_name
    ):
        _LOGGER.warning(
            "Write response name mismatch for %s = %s: paramName=%r",
            label,
            value,
            data["paramName"],
        )
        return False

    if "paramValue" in data:
        try:
            reported = Decimal(str(data["paramValue"]))
            requested = Decimal(str(value))
            matches = (
                reported.is_finite()
                and requested.is_finite()
                and reported == requested
            )
        except InvalidOperation:
            matches = False

        if not matches:
            _LOGGER.warning(
                "Write response value mismatch for %s = %s: paramValue=%r",
                label,
                value,
                data["paramValue"],
            )
            return False

    missing = [
        field
        for field in ("paramName", "paramValue")
        if field not in data
    ]
    if missing:
        _LOGGER.warning(
            "Write response for %s = %s is missing %s",
            label,
            value,
            ", ".join(missing),
        )

    _LOGGER.info(
        "API acknowledged write for %s = %s",
        label,
        value,
    )
    return True


async def make_api(
    session: ClientSession,
    host: str,
    username: str,
    password: str,
) -> EconetApi:
    """Factory: create and initialise the API client."""
    client = EconetClient(host, username, password, session)
    api = EconetApi(client)
    await api.async_init()
    return api
