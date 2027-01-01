"""Client for the alerts published on met.hu."""

import re
from dataclasses import dataclass

import aiohttp

from .const import BASE_URL, HTTP_TIMEOUT


class METAlertError(Exception):
    """The alerts could not be retrieved."""


@dataclass(frozen=True)
class Alerts:
    """Alerts in effect, with their levels."""

    levels: dict[str, int]
    issued: str | None


def parse(text: str) -> Alerts:
    """Collect the alerts, each type once with its highest level."""
    levels: dict[str, int] = {}
    # An alert is a row with the icon of its type, the icon of its level and its name
    cells = re.findall(r"<td class=[^>]*>(.*?)</td>", text, re.DOTALL)
    for level_cell, name_cell in zip(cells[1::3], cells[2::3], strict=True):
        name = re.sub(r"<.*?>", "", name_cell).strip()
        match = re.search(r"w(\d)\.gif", level_cell)
        levels[name] = max(int(match[1]) if match else 0, levels.get(name, 0))
    issued = re.search(r"Kiadva: (\d{4}-\d\d-\d\d \d\d:\d\d)", text)
    return Alerts(levels, issued[1] if issued else None)


async def async_fetch(
    session: aiohttp.ClientSession, queries: list[tuple[str, str]]
) -> Alerts:
    """Return the alerts of all queries, each given as source and area id."""
    answers = []
    try:
        for source, area in queries:
            async with session.get(
                BASE_URL,
                params={"id": source, "kod": area},
                timeout=aiohttp.ClientTimeout(total=HTTP_TIMEOUT),
            ) as response:
                response.raise_for_status()
                answer = await response.text()
            # Every valid answer has this table, also when there are no alerts
            if "class='stbl'" not in answer:
                raise METAlertError("Unexpected answer from met.hu")
            answers.append(answer)
        return parse("\n".join(answers))
    except (aiohttp.ClientError, TimeoutError) as err:
        raise METAlertError(f"Error connecting to met.hu: {err!r}") from err
    except ValueError as err:
        raise METAlertError(f"Unexpected answer from met.hu: {err!r}") from err
