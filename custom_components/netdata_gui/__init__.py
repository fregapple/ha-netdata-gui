"""Netdata GUI integration."""

from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import DOMAIN, PANEL_ELEMENT, PANEL_PATH, STATIC_URL, VERSION
from .manager import NetdataGuiManager
from .model import ConfigurationError
from .websocket_api import async_register


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    data = hass.data.setdefault(DOMAIN, {})
    manager = NetdataGuiManager(hass, entry.data)
    try:
        await manager.initialize()
    except ConfigurationError as err:
        raise ConfigEntryNotReady(str(err)) from err
    async_register(hass)
    if not data.get("static_registered"):
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(
                    STATIC_URL, str(Path(__file__).parent / "frontend"), False
                )
            ]
        )
        data["static_registered"] = True
    if frontend.async_panel_exists(hass, PANEL_PATH):
        frontend.async_remove_panel(hass, PANEL_PATH, warn_if_unknown=False)
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_PATH,
        webcomponent_name=PANEL_ELEMENT,
        sidebar_title="Netdata GUI",
        sidebar_icon="mdi:chart-line",
        module_url=f"{STATIC_URL}/netdata-gui-panel.js?v={VERSION}",
        require_admin=True,
        config_panel_domain=DOMAIN,
        trust_external=True,
    )
    data["manager"] = manager
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.get(DOMAIN, {}).pop("manager", None)
    if frontend.async_panel_exists(hass, PANEL_PATH):
        frontend.async_remove_panel(hass, PANEL_PATH, warn_if_unknown=False)
    return True
