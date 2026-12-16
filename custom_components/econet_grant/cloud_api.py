
"""Read-only EcoNET24 cloud API client for Grant Aerona.

This client is deliberately separate from the local controller API.
It uses a dedicated aiohttp session with its own cookie jar.

Only authentication and read-only parameter retrieval are supported.
No heat-pump settings can be changed through this client.
"""

from __future__ import annotations

import asyncio
from html.parser import HTMLParser
import logging
from typing import Any
from urllib.parse import urljoin, urlparse

import aiohttp
from yarl import URL

_LOGGER = logging.getLogger(__name__)

CLOUD_BASE_URL = "https://www.econet24.com"
LOGIN_PATH = "/login/"
GET_PARM_PATH = "/aweb/d/parm/v2/getParm"

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=20)


class EcoNetCloudError(Exception):
    """Base exception for EcoNET24 cloud errors."""


class EcoNetCloudAuthenticationError(EcoNetCloudError):
    """Raised when EcoNET24 authentication fails."""


class EcoNetCloudConnectionError(EcoNetCloudError):
    """Raised when EcoNET24 cannot be reached or returns unusable data."""


class _CsrfParser(HTMLParser):
    """Extract the Django CSRF hidden form field from the login page."""

    def __init__(self) -> None:
        super().__init__()
        self.token: str | None = None

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        """Capture csrfmiddlewaretoken without retaining the rest of the page."""
        if tag.lower() != "input":
            return

        attributes = dict(attrs)

        if attributes.get("name") == "csrfmiddlewaretoken":
            value = attributes.get("value")
            if value:
                self.token = value


class EcoNetCloudApi:
    """Read-only client for EcoNET24."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        username: str,
        password: str,
        uid: str,
    ) -> None:
        """Initialise the cloud client.

        The session must be separate from the local controller session
        and should have its own persistent cookie jar.
        """
        self._session = session
        self._username = username
        self._password = password
        self._uid = uid
        self._authenticated = False
        self._request_lock = asyncio.Lock()

    async def async_login(self) -> None:
        """Log in to EcoNET24 and retain its cookies in the session."""
        async with self._request_lock:
            await self._async_login_locked()

    async def _async_login_locked(self) -> None:
        """Perform the login sequence while holding the request lock."""
        if not self._username or not self._password:
            raise EcoNetCloudAuthenticationError(
                "EcoNET24 username and password have not been configured."
            )

        login_url = urljoin(CLOUD_BASE_URL, LOGIN_PATH)

        try:
            async with self._session.get(
                login_url,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=True,
            ) as response:
                if response.status != 200:
                    raise EcoNetCloudConnectionError(
                        f"EcoNET24 login page returned HTTP {response.status}."
                    )

                page = await response.text()

            parser = _CsrfParser()
            parser.feed(page)
            csrf_token = parser.token

            # Django normally also sets a csrftoken cookie.
            # Use it as a fallback if the hidden form field is absent.
            if not csrf_token:
                cookies = self._session.cookie_jar.filter_cookies(
                    URL(login_url)
                )
                csrf_cookie = cookies.get("csrftoken")

                if csrf_cookie:
                    csrf_token = csrf_cookie.value

            if not csrf_token:
                raise EcoNetCloudAuthenticationError(
                    "EcoNET24 did not provide a CSRF token on its login page."
                )

            headers = {
                "Referer": login_url,
                "Origin": CLOUD_BASE_URL,
                "Content-Type": "application/x-www-form-urlencoded",
            }

            form_data = {
                "csrfmiddlewaretoken": csrf_token,
                "username": self._username,
                "password": self._password,
            }

            async with self._session.post(
                login_url,
                data=form_data,
                headers=headers,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=True,
            ) as response:
                final_path = urlparse(str(response.url)).path

                if response.status != 200:
                    raise EcoNetCloudAuthenticationError(
                        f"EcoNET24 login returned HTTP {response.status}."
                    )

                # The observed successful login redirects through
                # /process/ to /main/. Remaining on /login/ indicates failure.
                if final_path.rstrip("/") == LOGIN_PATH.rstrip("/"):
                    raise EcoNetCloudAuthenticationError(
                        "EcoNET24 did not accept the login. "
                        "Check the cloud account credentials."
                    )

                await response.read()

            self._authenticated = True
            _LOGGER.debug("EcoNET24 login request completed.")

        except EcoNetCloudError:
            self._authenticated = False
            raise

        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            self._authenticated = False
            raise EcoNetCloudConnectionError(
                "Could not connect to EcoNET24 during login."
            ) from err

        except (ValueError, UnicodeError) as err:
            self._authenticated = False
            raise EcoNetCloudConnectionError(
                "EcoNET24 returned an unreadable login response."
            ) from err

    async def _async_fetch_parameters_locked(self) -> dict[str, Any]:
        """Fetch and validate parameter data while holding the request lock."""
        try:
            async with self._session.get(
                urljoin(CLOUD_BASE_URL, GET_PARM_PATH),
                params={"uid": self._uid},
                timeout=REQUEST_TIMEOUT,
                allow_redirects=True,
            ) as response:
                final_path = urlparse(str(response.url)).path

                if (
                    response.status in (401, 403)
                    or final_path.rstrip("/") == LOGIN_PATH.rstrip("/")
                ):
                    self._authenticated = False
                    raise EcoNetCloudAuthenticationError(
                        "EcoNET24 authentication expired or was rejected."
                    )

                if response.status != 200:
                    raise EcoNetCloudConnectionError(
                        "EcoNET24 readings request returned HTTP "
                        f"{response.status}."
                    )

                payload = await response.json(content_type=None)

        except EcoNetCloudError:
            raise

        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise EcoNetCloudConnectionError(
                "Could not retrieve readings from EcoNET24."
            ) from err

        except (ValueError, TypeError, UnicodeError) as err:
            raise EcoNetCloudConnectionError(
                "EcoNET24 returned an invalid readings response."
            ) from err

        if not isinstance(payload, dict):
            raise EcoNetCloudConnectionError(
                "EcoNET24 readings response was not a JSON object."
            )

        parameter_container = payload.get("p")

        if not isinstance(parameter_container, dict):
            raise EcoNetCloudConnectionError(
                "EcoNET24 response did not contain the expected parameter data."
            )

        parameters = parameter_container.get("pro")

        if not isinstance(parameters, dict):
            raise EcoNetCloudConnectionError(
                "EcoNET24 response did not contain the expected p.pro readings."
            )

        # Return only parameter values. Do not expose response metadata,
        # controller identifiers, hashes or permissions.
        return {
            str(key): value
            for key, value in parameters.items()
        }

    async def async_get_parameters(self) -> dict[str, Any]:
        """Retrieve the read-only getParm parameter dictionary.

        If the cloud session has expired, log in again and retry once.
        """
        async with self._request_lock:
            if not self._authenticated:
                await self._async_login_locked()

            try:
                return await self._async_fetch_parameters_locked()

            except EcoNetCloudAuthenticationError:
                # The session may have expired between polls.
                self._authenticated = False
                _LOGGER.debug(
                    "EcoNET24 session expired; attempting one fresh login."
                )

            # Re-authenticate once, then retry the read-only request.
            await self._async_login_locked()

            return await self._async_fetch_parameters_locked()
