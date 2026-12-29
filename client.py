"""Client for Gira IoT V3 REST API."""
from __future__ import annotations

import aiohttp
import json
import logging
import ssl
from typing import Any

from .const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_SSL, CONF_USERNAME

_LOGGER = logging.getLogger(__name__)

TIMEOUT = aiohttp.ClientTimeout(total=30)


def _mask_sensitive_data(data: Any) -> Any:
    """Mask sensitive fields in data for logging."""
    if isinstance(data, dict):
        masked = data.copy()
        sensitive_keys = ["password", "passwd", "token", "secret", "auth"]
        for key in sensitive_keys:
            if key in masked:
                masked[key] = "***MASKED***"
        return masked
    return data


class GiraClientError(Exception):
    """Base exception for Gira client."""


class GiraConnectionError(GiraClientError):
    """Exception raised when connection fails."""


class GiraAuthError(GiraClientError):
    """Exception raised when authentication fails."""


class GiraClient:
    """Client for communicating with Gira IoT device via REST API."""

    def __init__(
        self,
        host: str,
        port: int = 443,
        ssl: bool = True,
        username: str = "",
        password: str = "",
        verify_ssl: bool = False,
    ):
        """Initialize the Gira client.

        Args:
            host: Host address of Gira device
            port: Port number (default 443 for HTTPS)
            ssl: Use HTTPS if True (default True)
            username: Username for authentication
            password: Password for authentication
            verify_ssl: Verify SSL certificate (default False for self-signed certs)
        """
        self.host = host
        self.port = port
        self.ssl = ssl
        self.username = username
        self.password = password
        self.verify_ssl = verify_ssl
        self._session: aiohttp.ClientSession | None = None
        _LOGGER.debug(
            "Initializing GiraClient: host=%s, port=%s, ssl=%s, verify_ssl=%s",
            host,
            port,
            ssl,
            verify_ssl,
        )

    @property
    def base_url(self) -> str:
        """Return the base URL for API calls."""
        scheme = "https" if self.ssl else "http"
        return f"{scheme}://{self.host}:{self.port}"

    async def async_get_session(self) -> aiohttp.ClientSession:
        """Get or create aiohttp session."""
        if self._session is None:
            _LOGGER.debug("Creating new aiohttp session for %s", self.base_url)
            ssl_context = None
            if self.ssl and not self.verify_ssl:
                ssl_context = ssl.create_default_context()
                ssl_context.check_hostname = False
                ssl_context.verify_mode = ssl.CERT_NONE
                _LOGGER.debug("SSL verification disabled for self-signed certificates")

            connector = aiohttp.TCPConnector(ssl=ssl_context)
            self._session = aiohttp.ClientSession(connector=connector)
        return self._session

    async def async_close(self) -> None:
        """Close the aiohttp session."""
        if self._session:
            _LOGGER.debug("Closing aiohttp session")
            await self._session.close()
            self._session = None

    async def _async_request(
        self,
        method: str,
        endpoint: str,
        data: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Make an async request to the Gira API."""
        session = await self.async_get_session()
        auth = aiohttp.BasicAuth(self.username, self.password)
        url = f"{self.base_url}{endpoint}"

        # Log request details
        _LOGGER.debug("API Request: %s %s", method, endpoint)
        if params:
            _LOGGER.debug("Request params: %s", _mask_sensitive_data(params))
        if data:
            _LOGGER.debug("Request body: %s", json.dumps(_mask_sensitive_data(data), indent=2))

        try:
            async with session.request(
                method,
                url,
                json=data,
                params=params,
                auth=auth,
                timeout=TIMEOUT,
            ) as resp:
                response_text = await resp.text()

                # Log response details
                _LOGGER.debug("API Response: %s %s - Status: %d", method, endpoint, resp.status)

                if response_text:
                    try:
                        response_json = json.loads(response_text)
                        _LOGGER.debug(
                            "Response body: %s",
                            json.dumps(_mask_sensitive_data(response_json), indent=2),
                        )
                    except json.JSONDecodeError:
                        _LOGGER.debug("Response body (non-JSON): %s", response_text[:500])

                if resp.status == 401:
                    _LOGGER.error("Authentication failed: Invalid username or password")
                    raise GiraAuthError("Invalid username or password")
                if resp.status == 403:
                    _LOGGER.error("Authentication failed: Access forbidden")
                    raise GiraAuthError("Access forbidden")
                if resp.status >= 400:
                    error_msg = f"API error {resp.status}: {response_text}"
                    _LOGGER.error(error_msg)
                    raise GiraConnectionError(error_msg)

                if response_text:
                    return json.loads(response_text)
                return {}

        except aiohttp.ClientError as err:
            error_msg = f"Connection error: {err}"
            _LOGGER.error(error_msg)
            raise GiraConnectionError(error_msg) from err

    async def async_test_connection(self) -> bool:
        """Test connection to Gira device."""
        _LOGGER.info("Testing connection to Gira device at %s", self.base_url)
        try:
            await self._async_request("GET", "/api/status")
            _LOGGER.info("Connection test successful")
            return True
        except GiraClientError as err:
            _LOGGER.error("Connection test failed: %s", err)
            return False

    async def async_get_devices(self) -> list[dict[str, Any]]:
        """Get list of devices from Gira."""
        _LOGGER.info("Fetching device list from Gira")
        try:
            response = await self._async_request("GET", "/api/devices")
            devices = response if isinstance(response, list) else response.get("devices", [])
            _LOGGER.info("Successfully retrieved %d device(s)", len(devices))
            return devices
        except GiraClientError as err:
            _LOGGER.error("Failed to get devices: %s", err)
            return []

    async def async_get_device(self, device_id: str) -> dict[str, Any] | None:
        """Get a specific device by ID."""
        _LOGGER.info("Fetching device: %s", device_id)
        try:
            response = await self._async_request("GET", f"/api/devices/{device_id}")
            _LOGGER.info("Successfully retrieved device: %s", device_id)
            return response
        except GiraClientError as err:
            _LOGGER.error("Failed to get device %s: %s", device_id, err)
            return None

    async def async_get_device_state(self, device_id: str) -> dict[str, Any] | None:
        """Get the current state of a device."""
        _LOGGER.debug("Fetching state for device: %s", device_id)
        try:
            response = await self._async_request("GET", f"/api/devices/{device_id}/state")
            _LOGGER.debug("Successfully retrieved state for device: %s", device_id)
            return response
        except GiraClientError as err:
            _LOGGER.error("Failed to get device state for %s: %s", device_id, err)
            return None

    async def async_set_device_state(
        self, device_id: str, state: dict[str, Any]
    ) -> bool:
        """Set the state of a device."""
        _LOGGER.info("Setting state for device: %s", device_id)
        _LOGGER.debug("New state: %s", json.dumps(state, indent=2))
        try:
            await self._async_request("PUT", f"/api/devices/{device_id}/state", data=state)
            _LOGGER.info("Successfully set state for device: %s", device_id)
            return True
        except GiraClientError as err:
            _LOGGER.error("Failed to set device state for %s: %s", device_id, err)
            return False

    async def async_get_server_info(self) -> dict[str, Any] | None:
        """Get information about the Gira server."""
        _LOGGER.info("Fetching Gira server information")
        try:
            response = await self._async_request("GET", "/api/info")
            _LOGGER.info("Successfully retrieved server information")
            return response
        except GiraClientError as err:
            _LOGGER.error("Failed to get server info: %s", err)
            return None

    async def async_register_device(
        self, device_data: dict[str, Any]
    ) -> dict[str, Any] | None:
        """Register a new device with the Gira server."""
        _LOGGER.info("Registering new device with Gira")
        _LOGGER.debug("Device data: %s", json.dumps(_mask_sensitive_data(device_data), indent=2))
        try:
            response = await self._async_request(
                "POST", "/api/devices", data=device_data
            )
            _LOGGER.info("Successfully registered device with Gira")
            return response
        except GiraClientError as err:
            _LOGGER.error("Failed to register device: %s", err)
            return None

    async def async_unregister_device(self, device_id: str) -> bool:
        """Unregister a device from the Gira server."""
        _LOGGER.info("Unregistering device: %s", device_id)
        try:
            await self._async_request("DELETE", f"/api/devices/{device_id}")
            _LOGGER.info("Successfully unregistered device: %s", device_id)
            return True
        except GiraClientError as err:
            _LOGGER.error("Failed to unregister device %s: %s", device_id, err)
            return False

    async def async_register_client(
        self, client_uuid: str, client_name: str = "Home Assistant"
    ) -> dict[str, Any] | None:
        """Register Home Assistant instance as a client with Gira.

        Args:
            client_uuid: Home Assistant installation UUID
            client_name: Friendly name for the client (default: "Home Assistant")

        Returns:
            Registration response with client token/ID or None on failure
        """
        _LOGGER.info(
            "Registering Home Assistant client with Gira - Name: %s, UUID: %s",
            client_name,
            client_uuid,
        )
        try:
            registration_data = {
                "uuid": client_uuid,
                "name": client_name,
            }
            response = await self._async_request(
                "POST", "/api/clients", data=registration_data
            )
            _LOGGER.info("Successfully registered client with Gira: %s", client_uuid)
            return response
        except GiraClientError as err:
            _LOGGER.error("Failed to register client with Gira: %s", err)
            return None
