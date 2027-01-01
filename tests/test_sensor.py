"""Tests for the alert sensor."""

from datetime import timedelta

import aiohttp
import pytest
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.met_alerts_hu.sensor import BASE_URL

REGION_URL = f"{BASE_URL}wahx&kod=101"
COUNTY_URL = f"{BASE_URL}wbhx&kod=13"
ENTITY_ID = "sensor.met_alerts"


def page(title, *alerts):
    """Build an answer of met.hu, in the format it really has."""
    rows = "".join(
        f"""
		<tr>
			<td class='row1' width=31><img src='/images/warningb/x1.gif' border=0></td>
			<td class='row1' width=27><img src='/images/warningb/w{level}.gif' border=0></td>
			<td class='row1' width=170>{name}</td>
		</tr>"""
        for name, level in alerts
    )
    table = f"""
		<table cellspacing=1 cellpadding=0 class='stbl' width='100%'>
		<tr><th colspan=3>{title}</th></tr>"""
    if not alerts:
        return f"""{table}
		<tr><td colspan=3>&nbsp;Nincs érvényben riasztás</td></tr>
	</table>"""
    return f"""{table}{rows}
	</table>
	<div class='kt-friss'><div>Kiadva: 2027-01-01 21:02 (20:02 UTC)</div><div>[wbhx]</div></div>"""


async def setup(hass):
    """Set up the sensor from YAML."""
    config = {
        "platform": "met_alerts_hu",
        "name": "MET alerts",
        "region_id": "101",
        "county_id": "13",
    }
    assert await async_setup_component(hass, "sensor", {"sensor": config})
    await hass.async_block_till_done()


async def poll(hass, freezer, minutes=21):
    """Let the next poll happen."""
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done(wait_background_tasks=True)
    return hass.states.get(ENTITY_ID)


async def test_no_alerts(hass, aioclient_mock):
    """An answer without alerts is level 0."""
    aioclient_mock.get(REGION_URL, text=page("Budapest"))
    aioclient_mock.get(COUNTY_URL, text=page("Pest megye"))
    await setup(hass)
    state = hass.states.get(ENTITY_ID)
    assert state.state == "0"
    assert state.attributes["alerts"] == []
    assert state.attributes["nr_of_alerts"] == "0"
    assert state.attributes["successful_poll"] == "true"


async def test_alerts(hass, aioclient_mock):
    """The same alert in both answers counts once, with its highest level."""
    aioclient_mock.get(REGION_URL, text=page("Budapest", ("Széllökés", 1)))
    aioclient_mock.get(
        COUNTY_URL, text=page("Pest megye", ("Széllökés", 2), ("Havazás", 1))
    )
    await setup(hass)
    state = hass.states.get(ENTITY_ID)
    assert state.state == "2"
    assert state.attributes["alerts"] == [
        {"level": "2", "type": "Széllökés", "icon": "mdi:weather-windy"},
        {"level": "1", "type": "Havazás", "icon": "mdi:snowflake"},
    ]
    assert state.attributes["nr_of_alerts"] == "2"
    assert state.attributes["dominant_met_alert"] == "Széllökés"
    assert state.attributes["dominant_met_alert_value"] == 2
    assert state.attributes["updated"] == "2027-01-01 21:02"


@pytest.mark.parametrize(
    "failure",
    [
        {"exc": aiohttp.ClientError()},
        {"exc": TimeoutError()},
        {"status": 503},
        {"text": "<html>Maintenance</html>"},
    ],
)
async def test_failure_is_not_all_clear(hass, aioclient_mock, freezer, failure):
    """When met.hu fails, the alerts are kept for a while, then unavailable."""
    aioclient_mock.get(REGION_URL, text=page("Budapest"))
    aioclient_mock.get(COUNTY_URL, text=page("Pest megye", ("Széllökés", 3)))
    await setup(hass)
    assert hass.states.get(ENTITY_ID).state == "3"

    aioclient_mock.clear_requests()
    aioclient_mock.get(REGION_URL, text=page("Budapest"))
    aioclient_mock.get(COUNTY_URL, **failure)
    state = await poll(hass, freezer)
    assert state.state == "3"
    assert state.attributes["successful_poll"] == "false"

    assert (await poll(hass, freezer, 60)).state == "unavailable"

    aioclient_mock.clear_requests()
    aioclient_mock.get(REGION_URL, text=page("Budapest"))
    aioclient_mock.get(COUNTY_URL, text=page("Pest megye"))
    state = await poll(hass, freezer)
    assert state.state == "0"
    assert state.attributes["successful_poll"] == "true"


async def test_failure_at_start(hass, aioclient_mock):
    """Without any answer yet, the sensor is unavailable."""
    aioclient_mock.get(REGION_URL, exc=aiohttp.ClientError())
    await setup(hass)
    assert hass.states.get(ENTITY_ID).state == "unavailable"
