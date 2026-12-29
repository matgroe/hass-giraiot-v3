"""The Gira IoT V3 integration."""
from __future__ import annotations

import logging
from typing import Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .client import GiraClient
from .const import CONF_HOST, CONF_PORT, CONF_SSL, DOMAIN, LOGGER

PLATFORMS: Final = []

_LOGGER: logging.Logger = logging.getLogger(__name__)


def _get_ha_uuid(hass: HomeAssistant) -> str | None:
    """Get Home Assistant installation UUID."""
    try:
        # Try to get UUID from homeassistant core data
        if "homeassistant" in hass.data:
            ha_data = hass.data.get("homeassistant", {})
            if isinstance(ha_data, dict):
                uuid = ha_data.get("installation_uuid")
                if uuid:
                    return str(uuid)

        # Try alternative locations
        from homeassistant.core import CONFIG_DIR
        import uuid
        from pathlib import Path

        # Try to read UUID from .uuid file in config
        uuid_file = Path(hass.config.config_dir) / ".uuid"
        if uuid_file.exists():
            return uuid_file.read_text().strip()
    except Exception as err:
        _LOGGER.warning("Could not retrieve Home Assistant UUID: %s", err)

    return None


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Gira IoT V3 from a config entry."""
    hass.data.setdefault(DOMAIN, {})

    client = GiraClient(
        host=entry.data[CONF_HOST],
        port=entry.data.get(CONF_PORT, 443),
        ssl=entry.data.get(CONF_SSL, True),
        username=entry.data[CONF_USERNAME],
        password=entry.data[CONF_PASSWORD],
    )

    # Register Home Assistant as a client with Gira
    ha_uuid = _get_ha_uuid(hass)
    client_registration = None
    if ha_uuid:
        client_registration = await client.async_register_client(
            client_uuid=ha_uuid,
            client_name=f"Home Assistant - {hass.config.location_name or 'Default'}",
        )
    else:
        _LOGGER.warning("Could not obtain Home Assistant UUID for Gira registration")

    hass.data[DOMAIN][entry.entry_id] = {
        "client": client,
        "config": entry.data,
        "ha_uuid": ha_uuid,
        "registration": client_registration,
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        client = hass.data[DOMAIN][entry.entry_id].get("client")
        if client:
            await client.async_close()
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload_ok
