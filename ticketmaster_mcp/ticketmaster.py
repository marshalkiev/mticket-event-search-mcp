"""Ticketmaster Discovery API client: build query params and perform the GET."""

import logging
import time

import httpx

logger = logging.getLogger(__name__)

DISCOVERY_URL = "https://app.ticketmaster.com/discovery/v2/events.json"


def build_params(
    *,
    api_key: str,
    location: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    radius_km: int = 50,
    start_datetime: str | None = None,
    end_datetime: str | None = None,
    category: str = "music",
    keyword: str | None = None,
    limit: int = 20,
) -> dict:
    params: dict = {
        "apikey": api_key,
        "size": limit,
        "sort": "date,asc",
        "unit": "km",
        "radius": radius_km,
    }
    if latitude is not None and longitude is not None:
        params["latlong"] = f"{latitude},{longitude}"
    elif location:
        params["city"] = location
    if start_datetime:
        params["startDateTime"] = start_datetime
    if end_datetime:
        params["endDateTime"] = end_datetime
    if category:
        params["classificationName"] = category
    if keyword:
        params["keyword"] = keyword
    return params


def search(params: dict, transport: httpx.BaseTransport | None = None) -> dict:
    """GET the Discovery API and return parsed JSON. Raises httpx errors."""
    safe_params = {k: v for k, v in params.items() if k != "apikey"}
    logger.info("GET %s params=%s", DISCOVERY_URL, safe_params)
    started = time.monotonic()
    with httpx.Client(timeout=10.0, transport=transport) as client:
        response = client.get(DISCOVERY_URL, params=params)
        logger.info(
            "Ticketmaster responded HTTP %d in %.2fs (%d bytes)",
            response.status_code,
            time.monotonic() - started,
            len(response.content),
        )
        response.raise_for_status()
        return response.json()
