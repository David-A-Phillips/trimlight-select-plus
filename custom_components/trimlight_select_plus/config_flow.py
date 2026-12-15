"""One entry per controller."""
from ipaddress import IPv4Address

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, OptionsFlowWithReload
from homeassistant.core import callback
from homeassistant.util import dt as dt_util

from . import DOMAIN
from .protocol import Controller


def parent_options(data):
    parent = data.get("parent")
    return {"parent": parent} if parent and parent != "independent" else {}


def parent_field(hass, entry=None):
    entries = hass.config_entries.async_entries(DOMAIN)
    choices = {"independent": "Independent"}
    if not entry or not any(e.options.get("parent") == entry.entry_id for e in entries):
        choices.update({e.entry_id: e.title for e in entries if e != entry and not e.options.get("parent")})
    current = entry.options.get("parent", "") if entry else ""
    if current and current not in choices:
        choices[current] = "Unavailable primary"
    return {vol.Required("parent", default=current or "independent"): vol.In(choices)}


class MirrorOptions(OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=parent_options(user_input))
        return self.async_show_form(step_id="init", data_schema=vol.Schema(
            parent_field(self.hass, self.config_entry)
        ))


class SelectPlusFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return MirrorOptions()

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
                        data={"host": host}, options=parent_options(user_input),
                    )
        values = user_input or {"host": "", "name": ""}
        return self.async_show_form(step_id="user", errors=errors, data_schema=vol.Schema({
            vol.Required("host", default=values["host"]): str,
            vol.Required("name", default=values["name"]): str,
            **parent_field(self.hass),
        }))
