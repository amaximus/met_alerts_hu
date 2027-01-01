import logging
import re
import voluptuous as vol
import aiohttp
from datetime import datetime
from datetime import timedelta

from homeassistant.components.sensor import PLATFORM_SCHEMA
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.discovery import async_load_platform
from homeassistant.util import dt as dt_util

REQUIREMENTS = [ ]

_LOGGER = logging.getLogger(__name__)

CONF_ATTRIBUTION = "Data provided by met.hu"
CONF_COUNTY = 'county_id'
CONF_LANG = 'lang'
CONF_NAME = 'name'
CONF_REGION = 'region_id'

BASE_URL = 'https://www.met.hu/idojaras/veszelyjelzes/hover.php?id='

DEFAULT_COUNTY = ''
DEFAULT_ICON = 'mdi:weather-lightning-rainy'
DEFAULT_LANG = 'hu'
DEFAULT_NAME = 'MET Alerts HU'
DEFAULT_REGION = ''

HTTP_TIMEOUT = 30 # seconds
# After this long without an answer the last known alerts are considered outdated
KEEP_ON_FAILURE = timedelta(hours=1)
SCAN_INTERVAL = timedelta(minutes=20)
PLATFORM_SCHEMA = PLATFORM_SCHEMA.extend({
    vol.Optional(CONF_COUNTY, default=DEFAULT_COUNTY): cv.string,
    vol.Optional(CONF_LANG, default=DEFAULT_LANG): cv.string,
    vol.Optional(CONF_NAME, default=DEFAULT_NAME): cv.string,
    vol.Optional(CONF_REGION, default=DEFAULT_REGION): cv.string,
})

def _get_icon(argument):
    switcher = {
      "Zivatar": "mdi:weather-lightning-rainy",
      "Thunderstorm": "mdi:weather-lightning-rainy",
      "Felhőszakadás": "mdi:weather-pouring",
      "Torrential rain": "mdi:weather-pouring",
      "Széllökés": "mdi:weather-windy",
      "Wind Gust": "mdi:weather-windy",
      "Ónos eső": "mdi:weather-snowy-rainy",
      "Freezing rain": "mdi:weather-snowy-rainy",
      "Hófúvás": "mdi:weather-snowy-heavy",
      "Blowing snow": "mdi:weather-snowy-heavy",
      "Eső": "mdi:water-alert",
      "Rain": "mdi:water-alert",
      "Havazás": "mdi:snowflake",
      "Snowfall": "mdi:snowflake",
      "Extrém hideg": "mdi:snowflake-alert",
      "Low temperature": "mdi:snowflake-alert",
      "Hőség": "mdi:weather-sunny-alert",
      "Magas középhőmérséklet": "mdi:weather-sunny-alert",
      "High temperature": "mdi:weather-sunny-alert",
      "Tartós, sűrű köd": "mdi:weather-fog",
      "Dense fog": "mdi:weather-fog",
    }
    return switcher.get(argument)

async def async_setup_platform(hass, config, async_add_devices, discovery_info=None):
    name = config.get(CONF_NAME)
    lang = config.get(CONF_LANG)
    region_id = config.get(CONF_REGION)
    county_id = config.get(CONF_COUNTY)

    async_add_devices(
        [METAlertHUSensor(hass, name, lang, region_id, county_id )],update_before_add=True)

class METAlertError(Exception):
    """met.hu could not be read."""

async def _async_fetch(session, url):
    try:
      async with session.get(url, timeout=aiohttp.ClientTimeout(total=HTTP_TIMEOUT)) as response:
        rsp = await response.text()
    except (aiohttp.ClientError, TimeoutError, UnicodeDecodeError) as err:
      raise METAlertError("Error connecting to met.hu: " + repr(err)) from err
    if response.status != 200:
      raise METAlertError("met.hu answered with status " + str(response.status))
    # Every valid answer has this table, also when there are no alerts
    if "class='stbl'" not in rsp:
      raise METAlertError("Unexpected answer from met.hu")
    return rsp

def _parse(rsp):
    """Collect the alerts, each type once with its highest level."""
    levels = {}
    lines = rsp.split("\n")
    td_lines = [line for line in lines if "<td class=" in line]

    for i in range(len(td_lines)//3):
      a_type = re.sub(r'<.*?>','',td_lines[i*3+2]).strip()
      m = re.search(r'w(\d)\.gif',td_lines[i*3+1])
      a_lvl = int(m.group(1)) if m is not None else 0
      levels[a_type] = max(a_lvl, levels.get(a_type, 0))

    issued = [line for line in lines if ">Kiadva: " in line]
    if len(issued) > 0:
      last_upd = re.sub(r'<.*?>|\(.*?\)|\[w[ab][eh]x\]|Kiadva:','',issued[0]).strip()
    else:
      last_upd = datetime.now().strftime("%Y-%m-%d %H:%M")

    return {
      "alerts": [
        {"level": str(lvl), "type": a_type, "icon": _get_icon(a_type) or DEFAULT_ICON}
        for a_type, lvl in levels.items()
      ],
      "nr_of_alerts": str(len(levels)),
      "updated": last_upd,
      "successful_poll": "true",
    }

async def async_get_mdata(self):
    rsp = ''
    id1 = 'wahx'
    id2 = 'wbhx'

    if self._lang.lower() == 'en':
      id1 = 'waex'
      id2 = 'wbex'

    if len(self._region_id) != 0:
      rsp += await _async_fetch(self._session, BASE_URL + id1 + '&kod=' + self._region_id) + "\n"

    if len(self._county_id) != 0:
      rsp += await _async_fetch(self._session, BASE_URL + id2 + '&kod=' + self._county_id)

    mdata = _parse(rsp)
    _LOGGER.debug(mdata)
    return mdata

class METAlertHUSensor(Entity):

    def __init__(self, hass, name, lang, region_id, county_id):
        """Initialize the sensor."""
        self._hass = hass
        self._name = name
        self._lang = lang
        self._region_id = region_id
        self._county_id = county_id
        self._state = None
        self._mdata = {}
        self._last_success = None
        self._attr_available = False
        self._icon = DEFAULT_ICON
        self._session = async_get_clientsession(hass)

    @property
    def extra_state_attributes(self):
        attr = {}
        dominant_value = 0

        if 'alerts' in self._mdata:
            attr["alerts"] = self._mdata.get('alerts')

            for item in self._mdata['alerts']:
                val = item.get('level')
                if int(val) > dominant_value:
                    attr["dominant_met_alert_value"] = int(val)
                    attr["dominant_met_alert"] = item.get('type')
                    dominant_value = int(val)
            attr["updated"] = self._mdata.get('updated')
            attr["nr_of_alerts"] = self._mdata.get('nr_of_alerts')
        else:
            _LOGGER.debug("no alerts")
        attr["successful_poll"] = self._mdata.get('successful_poll')
        attr["provider"] = CONF_ATTRIBUTION
        return attr

    async def async_update(self):
        dominant_value = 0

        try:
            self._mdata = await async_get_mdata(self)
        except METAlertError as err:
            # Do not report 0 here: that would mean that there are no alerts
            keep = self._last_success is not None and \
                   dt_util.utcnow() - self._last_success < KEEP_ON_FAILURE
            if self._attr_available and not keep:
                _LOGGER.warning("No alerts available: %s", err)
            self._attr_available = keep
            self._mdata = {**self._mdata, "successful_poll": "false"}
            return self._state

        self._last_success = dt_util.utcnow()
        self._attr_available = True
        if 'alerts' in self._mdata:
            for item in self._mdata['alerts']:
                val = item.get('level')
                if int(val) > dominant_value:
                    dominant_value = int(val)
                    self._icon = _get_icon(item.get('type'))
                    if self._icon is None:
                       self._icon = DEFAULT_ICON

        self._state = dominant_value
        return self._state

    @property
    def name(self):
        return self._name

    @property
    def state(self):
        return self._state

    @property
    def icon(self):
        return self._icon
