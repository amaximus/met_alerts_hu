"""Tests for the alert sensor."""

from datetime import timedelta

import aiohttp
import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.met_alerts_hu.const import BASE_URL, COUNTIES, DOMAIN, REGIONS

REGION_URL = f"{BASE_URL}?id=wahx&kod=101"
COUNTY_URL = f"{BASE_URL}?id=wbhx&kod=13"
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


DATA = {"name": "MET alerts", "region_id": "101", "county_id": "13", "lang": "hu"}


async def setup(hass, **changes):
    """Set up a config entry."""
    entry = MockConfigEntry(domain=DOMAIN, title="MET alerts", data={**DATA, **changes})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def setup_yaml(hass, *sensors):
    """Set up sensors from YAML."""
    config = [{"platform": DOMAIN, **sensor} for sensor in sensors]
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
    """Without an answer the setup is retried."""
    aioclient_mock.get(REGION_URL, exc=aiohttp.ClientError())
    entry = await setup(hass)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_unload(hass, aioclient_mock):
    """An entry can be unloaded."""
    aioclient_mock.get(REGION_URL, text=page("Budapest"))
    entry = await setup(hass, county_id="")
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_english(hass, aioclient_mock):
    """The alerts can be asked in English."""
    url = f"{BASE_URL}?id=wbex&kod=13"
    aioclient_mock.get(url, text=page("Pest megye", ("Wind Gust", 1)))
    await setup(hass, region_id="", lang="en")
    state = hass.states.get(ENTITY_ID)
    assert state.attributes["dominant_met_alert"] == "Wind Gust"
    assert state.attributes["icon"] == "mdi:weather-windy"


async def test_user_flow(hass, aioclient_mock):
    """An area is set up from the UI, once."""
    aioclient_mock.get(f"{BASE_URL}?id=wahx&kod=1202", exc=TimeoutError())
    flow = hass.config_entries.flow

    async def start(user_input):
        result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        return await flow.async_configure(result["flow_id"], user_input)

    result = await start({"lang": "hu"})
    assert result["errors"] == {"base": "no_area"}

    user_input = {"region_id": "1202", "lang": "hu"}
    result = await flow.async_configure(result["flow_id"], user_input)
    assert result["errors"] == {"base": "cannot_connect"}

    aioclient_mock.clear_requests()
    answer = page("Bátonyterenyei járás", ("Havazás", 1))
    aioclient_mock.get(f"{BASE_URL}?id=wahx&kod=1202", text=answer)
    result = await flow.async_configure(result["flow_id"], user_input)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "MET Alerts Bátonyterenyei járás"
    await hass.async_block_till_done()
    assert hass.states.get("sensor.met_alerts_batonyterenyei_jaras").state == "1"

    result = await start(user_input)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure(hass, aioclient_mock):
    """The area can be changed, and removed when another one is left."""
    aioclient_mock.get(REGION_URL, text=page("Budapest"))
    aioclient_mock.get(COUNTY_URL, text=page("Pest megye", ("Havazás", 2)))
    entry = await setup(hass, region_id="101", county_id="")
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"county_id": "13", "lang": "hu"}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data == {**DATA, "region_id": ""}
    assert hass.states.get(ENTITY_ID).state == "2"


async def test_yaml_import(hass, aioclient_mock):
    """A YAML sensor is imported with its name, and only once."""
    aioclient_mock.get(REGION_URL, text=page("Budapest"))
    aioclient_mock.get(COUNTY_URL, text=page("Pest megye", ("Széllökés", 1)))
    sensor = {"name": "MET alerts", "region_id": 101, "county_id": 13}
    await setup_yaml(hass, sensor, sensor)
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    assert entry.data == DATA
    assert hass.states.get(ENTITY_ID).state == "1"
    assert er.async_get(hass).async_get(ENTITY_ID).unique_id == entry.entry_id
    issues = ir.async_get(hass).issues
    assert ("homeassistant", f"deprecated_yaml_{DOMAIN}") in issues


@pytest.mark.parametrize(
    "area", [{}, {"region_id": 9999}, {"region_id": 101, "county_id": 1}]
)
async def test_yaml_import_unknown_area(hass, area):
    """A YAML sensor without a valid area raises an issue."""
    await setup_yaml(hass, {"name": "Alerts", **area})
    assert not hass.config_entries.async_entries(DOMAIN)
    assert (DOMAIN, "yaml_import_alerts") in ir.async_get(hass).issues


def test_areas():
    """Every district belongs to a county."""
    assert {region[:-2] for region in REGIONS} == {"1", *COUNTIES}
