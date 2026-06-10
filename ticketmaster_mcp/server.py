"""FastMCP server exposing the search_events tool over streamable HTTP or stdio."""

import logging
import os
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone

import httpx
from mcp.server.fastmcp import FastMCP

from . import cache, db
from .models import event_from_raw
from .ticketmaster import build_params, search

logger = logging.getLogger(__name__)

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
    logger.info(
        "search_events called: location=%r latitude=%s longitude=%s radius_km=%s "
        "start_date=%r end_date=%r days_ahead=%s category=%r keyword=%r limit=%s",
        location, latitude, longitude, radius_km,
        start_date, end_date, days_ahead, category, keyword, limit,
    )
    api_key = os.environ.get("TICKETMASTER_API_KEY")
    if not api_key:
        logger.error("search_events failed: TICKETMASTER_API_KEY is not set")
        raise ValueError(
            "TICKETMASTER_API_KEY is not set. Get a free key at "
            "https://developer.ticketmaster.com/ and export it."
        )

    try:
        validate_location(location, latitude, longitude)
    except ValueError as exc:
        logger.error("search_events rejected invalid arguments: %s", exc)
        raise
    start, end = resolve_window(start_date, end_date, days_ahead)

    engine = db.get_engine()
    fingerprint = norm = None
    if engine is None:
        logger.info("cache disabled (DATABASE_URL not set); querying Ticketmaster directly")
    else:
        fingerprint, norm = cache.normalize_query(
            location=location,
            latitude=latitude,
            longitude=longitude,
            radius_km=radius_km,
            start=start,
            end=end,
            category=category,
            keyword=keyword,
            limit=limit,
        )
        try:
            hit = cache.get_cached_events(
                engine, fingerprint, datetime.now(timezone.utc)
            )
        except Exception:
            logger.warning("cache lookup failed; falling back to API", exc_info=True)
            hit = None
        if hit is not None:
            logger.info(
                "cache hit (fingerprint=%s); returning %d cached event(s)",
                fingerprint[:12], len(hit.get("events", [])),
            )
            return hit
        logger.info("cache miss (fingerprint=%s); querying Ticketmaster", fingerprint[:12])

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
        logger.error(
            "Ticketmaster returned HTTP %s, body: %s", code, exc.response.text[:500]
        )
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
        logger.error(
            "Ticketmaster request failed: %s: %s", exc.__class__.__name__, exc
        )
        raise RuntimeError(
            f"Could not reach Ticketmaster ({exc.__class__.__name__})."
        )

    raw_events = data.get("_embedded", {}).get("events", [])
    events = [asdict(event_from_raw(e)) for e in raw_events]
    logger.info("Ticketmaster returned %d event(s)", len(events))
    if not events:
        result = {"events": [], "note": "no events found for these criteria"}
    else:
        result = {"events": events, "count": len(events)}

    if engine is not None and fingerprint is not None:
        try:
            cache.store_search(
                engine,
                fingerprint,
                norm,
                events,
                result.get("note"),
                datetime.now(timezone.utc),
            )
        except Exception:
            logger.warning("cache write failed; serving API result", exc_info=True)

    return result


def main() -> None:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        force=True,
    )
    # httpx logs full request URLs at INFO, which would leak the apikey param.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    transport = os.environ.get("MCP_TRANSPORT", "streamable-http")
    logger.info("Starting ticketmaster-events MCP server (transport=%s)", transport)
    if transport == "stdio":
        mcp.run(transport="stdio")
    else:
        mcp.run(transport="streamable-http")
