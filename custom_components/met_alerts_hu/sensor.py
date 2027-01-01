"""Sensor for MET Alerts Hungary."""

from typing import Any

import voluptuous as vol
from homeassistant.components.sensor import PLATFORM_SCHEMA, SensorEntity
from homeassistant.config_entries import SOURCE_IMPORT
from homeassistant.const import CONF_NAME
from homeassistant.core import DOMAIN as HOMEASSISTANT_DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.issue_registry import IssueSeverity, async_create_issue
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from .const import (
    ATTRIBUTION,
    CONF_COUNTY,
    CONF_LANG,
    CONF_REGION,
    DEFAULT_COUNTY,
    DEFAULT_ICON,
    DEFAULT_LANG,
    DEFAULT_NAME,
    DEFAULT_REGION,
    DOMAIN,
    ICONS,
)
from .coordinator import METAlertConfigEntry, METAlertCoordinator

PLATFORM_SCHEMA = PLATFORM_SCHEMA.extend(
    {
        vol.Optional(CONF_COUNTY, default=DEFAULT_COUNTY): cv.string,
        vol.Optional(CONF_LANG, default=DEFAULT_LANG): cv.string,
        vol.Optional(CONF_NAME, default=DEFAULT_NAME): cv.string,
        vol.Optional(CONF_REGION, default=DEFAULT_REGION): cv.string,
    }
)


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Import the YAML configuration into a config entry."""
    keys = (CONF_NAME, CONF_REGION, CONF_COUNTY, CONF_LANG)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_IMPORT},
        data={key: config[key] for key in keys},
    )
    if (
        result["type"] is FlowResultType.ABORT
        and result["reason"] != "already_configured"
    ):
        async_create_issue(
            hass,
            DOMAIN,
            f"yaml_import_{slugify(config[CONF_NAME])}",
            is_fixable=False,
            severity=IssueSeverity.ERROR,
            translation_key="yaml_import_unknown_area",
            translation_placeholders={
                "name": config[CONF_NAME],
                "region_id": config[CONF_REGION] or "-",
                "county_id": config[CONF_COUNTY] or "-",
            },
        )
        return
    async_create_issue(
        hass,
        HOMEASSISTANT_DOMAIN,
        f"deprecated_yaml_{DOMAIN}",
        is_fixable=False,
        issue_domain=DOMAIN,
        severity=IssueSeverity.WARNING,
        translation_key="deprecated_yaml",
        translation_placeholders={
            "domain": DOMAIN,
            "integration_title": "Meteo Alert Hungary",
        },
        breaks_in_ha_version=None,
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: METAlertConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the sensor of an area."""
    async_add_entities([METAlertSensor(entry.runtime_data)])


class METAlertSensor(CoordinatorEntity[METAlertCoordinator], SensorEntity):
    """The highest alert level, with all alerts as attributes."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, coordinator: METAlertCoordinator) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.data[CONF_NAME],
            manufacturer="HungaroMet",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def _dominant(self) -> str | None:
        """Return the alert with the highest level, the first one if several."""
        levels = self.coordinator.data.alerts.levels
        return max(levels, key=levels.__getitem__) if any(levels.values()) else None

    @property
    def native_value(self) -> int:
        """Return the highest level, 0 when there are no alerts."""
        return max(self.coordinator.data.alerts.levels.values(), default=0)

    @property
    def icon(self) -> str:
        """Return the icon of the dominant alert."""
        return ICONS.get(self._dominant or "", DEFAULT_ICON)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the attributes, in the format existing cards rely on."""
        data = self.coordinator.data
        attributes: dict[str, Any] = {
            "alerts": [
                {
                    "level": str(level),
                    "type": name,
                    "icon": ICONS.get(name, DEFAULT_ICON),
                }
                for name, level in data.alerts.levels.items()
            ]
        }
        if dominant := self._dominant:
            attributes["dominant_met_alert_value"] = self.native_value
            attributes["dominant_met_alert"] = dominant
        attributes["updated"] = data.alerts.issued or data.last_success.strftime(
            "%Y-%m-%d %H:%M"
        )
        attributes["nr_of_alerts"] = str(len(data.alerts.levels))
        attributes["successful_poll"] = str(data.successful).lower()
        attributes["provider"] = ATTRIBUTION
        return attributes
