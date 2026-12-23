"""Load the pure model without importing Home Assistant."""

import importlib
from pathlib import Path
import sys
import types

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "netdata_gui_test"
package = types.ModuleType(PACKAGE)
package.__path__ = [str(ROOT / "custom_components" / "netdata_gui")]
sys.modules[PACKAGE] = package
model = importlib.import_module(f"{PACKAGE}.model")
const = importlib.import_module(f"{PACKAGE}.const")


@pytest.fixture
def manager_module(monkeypatch):
    """Provide the manager with minimal HA API stubs for isolated tests."""
    homeassistant = types.ModuleType("homeassistant")
    config = types.ModuleType("homeassistant.config")
    config.async_hass_config_yaml = None
    config.find_annotation = None
    core = types.ModuleType("homeassistant.core")
    core.HomeAssistant = object
    helpers = types.ModuleType("homeassistant.helpers")
    aiohttp_client = types.ModuleType("homeassistant.helpers.aiohttp_client")
    aiohttp_client.async_get_clientsession = None
    for module in (homeassistant, config, core, helpers, aiohttp_client):
        monkeypatch.setitem(sys.modules, module.__name__, module)
    sys.modules.pop(f"{PACKAGE}.manager", None)
    return importlib.import_module(f"{PACKAGE}.manager")
