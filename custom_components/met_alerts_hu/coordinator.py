"""Data update coordinator for MET Alerts Hungary."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import Alerts, METAlertError, async_fetch
from .const import (
    CONF_COUNTY,
    CONF_LANG,
    CONF_REGION,
    DOMAIN,
    KEEP_ON_FAILURE,
    LOGGER,
    SCAN_INTERVAL,
    SOURCES,
)

type METAlertConfigEntry = ConfigEntry[METAlertCoordinator]


def queries(data: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Return what to ask from met.hu for a configuration."""
    region_source, county_source = SOURCES[data[CONF_LANG]]
    result = []
    if data[CONF_REGION]:
        result.append((region_source, data[CONF_REGION]))
    if data[CONF_COUNTY]:
        result.append((county_source, data[CONF_COUNTY]))
    return result


@dataclass(frozen=True)
class METAlertData:
    """The last known alerts."""

    alerts: Alerts
    last_success: datetime
    successful: bool = True


class METAlertCoordinator(DataUpdateCoordinator[METAlertData]):
    """Fetch the alerts of an area."""

    config_entry: METAlertConfigEntry

    def __init__(self, hass: HomeAssistant, entry: METAlertConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )

    async def _async_update_data(self) -> METAlertData:
        """Fetch the alerts in effect."""
        now = dt_util.now()
        try:
            alerts = await async_fetch(
                async_get_clientsession(self.hass), queries(self.config_entry.data)
            )
        except METAlertError as err:
            # An outage must not look like there were no alerts
            if self.data and now - self.data.last_success < KEEP_ON_FAILURE:
                LOGGER.debug("Keeping the alerts fetched earlier: %s", err)
                return replace(self.data, successful=False)
            raise UpdateFailed(str(err)) from err
        return METAlertData(alerts, now)
