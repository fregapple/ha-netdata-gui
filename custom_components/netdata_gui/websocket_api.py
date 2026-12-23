"""Administrator-only commands for the panel."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .model import ConfigurationError

_LOGGER = logging.getLogger(__name__)


@websocket_api.websocket_command({vol.Required("type"): "netdata_gui/state"})
@websocket_api.require_admin
@websocket_api.async_response
async def state(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    try:
        manager = hass.data.get(DOMAIN, {}).get("manager")
        if manager is None:
            raise ConfigurationError("Netdata GUI is not available.")
        connection.send_result(msg["id"], await manager.state())
    except (ConfigurationError, HomeAssistantError) as err:
        _LOGGER.warning("Netdata GUI state failed: %s", err)
        connection.send_error(msg["id"], "netdata_gui_error", str(err))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "netdata_gui/save",
        vol.Required("selected"): list,
        vol.Required("revision"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def save(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    try:
        manager = hass.data.get(DOMAIN, {}).get("manager")
        if manager is None:
            raise ConfigurationError("Netdata GUI is not available.")
        await manager.save(msg["selected"], msg["revision"])
        connection.send_result(msg["id"], {"saved": True})
    except (ConfigurationError, HomeAssistantError) as err:
        _LOGGER.warning("Netdata GUI save failed: %s", err)
        connection.send_error(msg["id"], "netdata_gui_error", str(err))


@callback
def async_register(hass: HomeAssistant) -> None:
    data = hass.data.setdefault(DOMAIN, {})
    if not data.get("commands_registered"):
        websocket_api.async_register_command(hass, state)
        websocket_api.async_register_command(hass, save)
        data["commands_registered"] = True
