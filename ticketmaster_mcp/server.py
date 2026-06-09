"""FastMCP server exposing the search_events tool over streamable HTTP or stdio."""

import os
from dataclasses import asdict
from datetime import date, timedelta

import httpx
from mcp.server.fastmcp import FastMCP

from .models import event_from_raw
from .ticketmaster import build_params, search

mcp = FastMCP(
    "ticketmaster-events",
    host=os.environ.get("MCP_HOST", "127.0.0.1"),
    port=int(os.environ.get("MCP_PORT", "8000")),
    stateless_http=True,
)


def validate_location(
    location: str | None, latitude: float | None, longitude: float | None
) -> None:
    if latitude is None and longitude is None:
        if not location:
            raise ValueError(
                "Provide a location (town/city) or both latitude and longitude."
            )
        return
    if latitude is None:
        raise ValueError("latitude is required when longitude is given.")
    if longitude is None:
        raise ValueError("longitude is required when latitude is given.")


def resolve_window(
    start_date: str | None, end_date: str | None, days_ahead: int | None
) -> tuple[str, str | None]:
    start = start_date or date.today().isoformat()
    if end_date:
        return start, end_date
    if days_ahead is not None:
        end = (date.fromisoformat(start) + timedelta(days=days_ahead)).isoformat()
        return start, end
    return start, None


def to_utc(iso_date: str, end_of_day: bool = False) -> str:
    clock = "23:59:59" if end_of_day else "00:00:00"
    return f"{iso_date}T{clock}Z"


@mcp.tool()
def search_events(
    location: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    radius_km: int = 50,
    start_date: str | None = None,
    end_date: str | None = None,
    days_ahead: int | None = None,
    category: str = "music",
    keyword: str | None = None,
    limit: int = 20,
) -> dict:
    """Search events/concerts by location and time window.

    Provide either `location` (a town/city) or both `latitude` and `longitude`.
    `radius_km` applies to the search area (default 50 km). The time window
    defaults to starting today; pass `days_ahead` (e.g. 30) or an explicit
    `end_date` (ISO YYYY-MM-DD). `category` defaults to "music"; override it for
    other segments (e.g. "sports", "theatre"). `keyword` filters by free text.
    """
    api_key = os.environ.get("TICKETMASTER_API_KEY")
    if not api_key:
        raise ValueError(
            "TICKETMASTER_API_KEY is not set. Get a free key at "
            "https://developer.ticketmaster.com/ and export it."
        )

    validate_location(location, latitude, longitude)
    start, end = resolve_window(start_date, end_date, days_ahead)

    params = build_params(
        api_key=api_key,
        location=location,
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        start_datetime=to_utc(start),
        end_datetime=to_utc(end, end_of_day=True) if end else None,
        category=category,
        keyword=keyword,
        limit=limit,
    )

    try:
        data = search(params)
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        if code == 401:
            raise RuntimeError(
                "Ticketmaster rejected the API key (401). Check TICKETMASTER_API_KEY."
            )
        if code == 429:
            raise RuntimeError(
                "Ticketmaster rate limit reached (429). Try again later."
            )
        raise RuntimeError(f"Ticketmaster API error ({code}).")
    except httpx.RequestError as exc:
        raise RuntimeError(
            f"Could not reach Ticketmaster ({exc.__class__.__name__})."
        )

    raw_events = data.get("_embedded", {}).get("events", [])
    events = [asdict(event_from_raw(e)) for e in raw_events]
    if not events:
        return {"events": [], "note": "no events found for these criteria"}
    return {"events": events, "count": len(events)}


def main() -> None:
    transport = os.environ.get("MCP_TRANSPORT", "streamable-http")
    if transport == "stdio":
        mcp.run(transport="stdio")
    else:
        mcp.run(transport="streamable-http")
