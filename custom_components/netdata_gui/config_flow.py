"""Set up the Netdata server used by the GUI."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from yarl import URL

from .const import DOMAIN
from .manager import fetch_metrics
from .model import ConfigurationError


class NetdataGuiConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Configure a single Netdata GUI connection."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="already_configured")
        errors = {}
        if user_input is not None:
            host = user_input["host"].strip()
            try:
                URL.build(scheme="http", host=host, port=user_input["port"])
                if not host or any(char in host for char in "/?#@"):
                    raise ValueError("Invalid host")
            except ValueError:
                errors["base"] = "invalid_host"
            else:
                try:
                    await fetch_metrics(self.hass, host, user_input["port"])
                except ConfigurationError:
                    errors["base"] = "cannot_connect"
                else:
                    return self.async_create_entry(
                        title="Netdata GUI",
                        data={
                            "host": host,
                            "port": user_input["port"],
                            "name": user_input["name"],
                        },
                    )
        values = user_input or {}
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required("host", default=values.get("host", "localhost")): str,
                    vol.Required("port", default=values.get("port", 19999)): vol.All(
                        vol.Coerce(int), vol.Range(min=1, max=65535)
                    ),
                    vol.Required(
                        "name", default=values.get("name", "Netdata")
                    ): vol.All(str, vol.Length(min=1)),
                }
            ),
            errors=errors,
        )
