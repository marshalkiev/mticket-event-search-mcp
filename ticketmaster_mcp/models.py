"""Map raw Ticketmaster Discovery API events into a clean Event shape."""

from dataclasses import dataclass


@dataclass
class Event:
    name: str
    date: str | None
    venue: str | None
    town: str | None
    country: str | None
    url: str | None
    price_range: str | None
    tm_id: str | None = None


def _extract_date(raw: dict) -> str | None:
    start = raw.get("dates", {}).get("start", {})
    local_date = start.get("localDate")
    local_time = start.get("localTime")
    if local_date and local_time:
        return f"{local_date}T{local_time}"
    if local_date:
        return local_date
    return start.get("dateTime")


def _extract_venue(raw: dict) -> tuple[str | None, str | None, str | None]:
    venues = raw.get("_embedded", {}).get("venues", [])
    if not venues:
        return None, None, None
    venue = venues[0]
    name = venue.get("name")
    town = venue.get("city", {}).get("name")
    country = venue.get("country", {}).get("name")
    return name, town, country


def _extract_price(raw: dict) -> str | None:
    ranges = raw.get("priceRanges")
    if not ranges:
        return None
    pr = ranges[0]
    low = pr.get("min")
    high = pr.get("max")
    currency = pr.get("currency", "")
    if low is None and high is None:
        return None
    return f"{low}-{high} {currency}".strip()


def event_from_raw(raw: dict) -> Event:
    venue, town, country = _extract_venue(raw)
    return Event(
        name=raw.get("name", "Unknown event"),
        date=_extract_date(raw),
        venue=venue,
        town=town,
        country=country,
        url=raw.get("url"),
        price_range=_extract_price(raw),
        tm_id=raw.get("id"),
    )
