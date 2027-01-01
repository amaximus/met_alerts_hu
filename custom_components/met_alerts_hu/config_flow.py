"""Config flow for MET Alerts Hungary."""

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_NAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .api import METAlertError, async_fetch
from .const import (
    CONF_COUNTY,
    CONF_LANG,
    CONF_REGION,
    COUNTIES,
    DEFAULT_LANG,
    DOMAIN,
    LOGGER,
    REGIONS,
    SOURCES,
)
from .coordinator import queries


def _area_selector(areas: dict[str, str]) -> SelectSelector:
    """Return a drop-down list of areas."""
    return SelectSelector(
        SelectSelectorConfig(
            options=[
                SelectOptionDict(value=area, label=label)
                for area, label in areas.items()
            ],
            mode=SelectSelectorMode.DROPDOWN,
            sort=True,
        )
    )


SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_REGION): _area_selector(REGIONS),
        vol.Optional(CONF_COUNTY): _area_selector(COUNTIES),
        vol.Required(CONF_LANG, default=DEFAULT_LANG): SelectSelector(
            SelectSelectorConfig(
                options=[
                    SelectOptionDict(value="hu", label="Magyar"),
                    SelectOptionDict(value="en", label="English"),
                ],
                mode=SelectSelectorMode.DROPDOWN,
            )
        ),
    }
)


def _default_name(data: Mapping[str, Any]) -> str:
    """Return a name after the area."""
    return f"MET Alerts {REGIONS.get(data[CONF_REGION]) or COUNTIES[data[CONF_COUNTY]]}"


class METAlertConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the setup of an area."""

    VERSION = 1

    async def _async_validate(self, data: dict[str, Any]) -> dict[str, str]:
        """Check that an area was chosen and met.hu answers."""
        if not data[CONF_REGION] and not data[CONF_COUNTY]:
            return {"base": "no_area"}
        try:
            await async_fetch(async_get_clientsession(self.hass), queries(data))
        except METAlertError as err:
            LOGGER.debug("Validation failed: %s", err)
            return {"base": "cannot_connect"}
        return {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set up an area from the UI."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {CONF_REGION: "", CONF_COUNTY: "", **user_input}
            self._async_abort_entries_match(data)
            errors = await self._async_validate(data)
            if not errors:
                name = _default_name(data)
                return self.async_create_entry(
                    title=name, data={**data, CONF_NAME: name}
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the area or the language."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {CONF_REGION: "", CONF_COUNTY: "", **user_input}
            if any(entry.data[key] != value for key, value in data.items()):
                self._async_abort_entries_match(data)
            errors = await self._async_validate(data)
            if not errors:
                title = entry.title
                data[CONF_NAME] = entry.data[CONF_NAME]
                # Follow the area, unless the user chose a name of their own
                if data[CONF_NAME] == _default_name(entry.data):
                    data[CONF_NAME] = _default_name(data)
                    if title == entry.data[CONF_NAME]:
                        title = data[CONF_NAME]
                return self.async_update_reload_and_abort(entry, title=title, data=data)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                SCHEMA, user_input or {k: v for k, v in entry.data.items() if v}
            ),
            errors=errors,
        )

    async def async_step_import(self, import_data: dict[str, Any]) -> ConfigFlowResult:
        """Import a sensor from configuration.yaml."""
        region = import_data[CONF_REGION].strip().lstrip("0")
        county = import_data[CONF_COUNTY].strip().lstrip("0")
        # met.hu answers in Hungarian to everything but English
        lang = import_data[CONF_LANG].strip().lower()
        lang = lang if lang in SOURCES else DEFAULT_LANG
        if (
            not (region or county)
            or (region and region not in REGIONS)
            or (county and county not in COUNTIES)
        ):
            return self.async_abort(reason="unknown_area")
        name = import_data[CONF_NAME]
        # Identifies the YAML sensor even after its entry has been reconfigured
        await self.async_set_unique_id(f"{region}_{county}_{lang}_{name}")
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=name,
            data={
                CONF_NAME: name,
                CONF_REGION: region,
                CONF_COUNTY: county,
                CONF_LANG: lang,
            },
        )
