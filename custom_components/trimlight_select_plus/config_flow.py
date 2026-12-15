"""One entry per controller."""
from ipaddress import IPv4Address

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow
from homeassistant.util import dt as dt_util

from . import DOMAIN
from .protocol import Controller


class SelectPlusFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input:
            host = user_input["host"].strip()
            try:
                IPv4Address(host)
            except ValueError:
                errors["host"] = "invalid_host"
            else:
                await self.async_set_unique_id(host)
                self._abort_if_unique_id_configured()
                try:
                    info = await Controller(host, dt_util.now).exchange()
                except (OSError, EOFError, ValueError):
                    errors["base"] = "cannot_connect"
                else:
                    return self.async_create_entry(
                        title=user_input["name"].strip() or info.name or host,
                        data={"host": host},
                    )
        values = user_input or {"host": "", "name": ""}
        return self.async_show_form(step_id="user", errors=errors, data_schema=vol.Schema({
            vol.Required(key, default=value): str for key, value in values.items()
        }))
