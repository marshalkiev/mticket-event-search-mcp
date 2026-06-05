"""FastMCP server exposing the search_events tool over stdio."""

import os
from datetime import date, timedelta

import httpx
from mcp.server.fastmcp import FastMCP

from .models import event_from_raw
from .ticketmaster import build_params, search

mcp = FastMCP("ticketmaster-events")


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


def main() -> None:
    mcp.run()
