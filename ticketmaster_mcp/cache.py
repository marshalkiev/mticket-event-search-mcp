"""Cache-key normalization, TTL tiering, and PostgreSQL repository functions."""

import hashlib
import json
import os
from datetime import date, timedelta


def _clean(text: str | None) -> str | None:
    if text is None:
        return None
    cleaned = text.strip().lower()
    return cleaned or None


def normalize_query(
    *,
    location: str | None,
    latitude: float | None,
    longitude: float | None,
    radius_km: int,
    start: str,
    end: str | None,
    category: str | None,
    keyword: str | None,
    limit: int,
) -> tuple[str, dict]:
    """Canonicalize search params and return (sha256 fingerprint, normalized dict).

    Mirrors build_params precedence: lat/long (rounded to ~11 m) wins over
    location. `start` must be the resolved window start, so today-relative
    searches naturally produce a new key tomorrow. The API key is never part
    of the fingerprint.
    """
    if latitude is not None and longitude is not None:
        norm: dict = {
            "location": None,
            "latitude": round(latitude, 4),
            "longitude": round(longitude, 4),
        }
    else:
        norm = {"location": _clean(location), "latitude": None, "longitude": None}
    norm.update(
        radius_km=int(radius_km),
        start=start,
        end=end,
        category=_clean(category),
        keyword=_clean(keyword),
        limit=int(limit),
    )
    canonical = json.dumps(norm, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest(), norm


def compute_ttl(start_date: str, today: date | None = None) -> timedelta:
    """Tiered TTL: windows that include today churn fast, future-only ones slowly."""
    today = today or date.today()
    if date.fromisoformat(start_date) <= today:
        minutes = int(os.environ.get("TM_CACHE_TTL_TODAY_MINUTES", "15"))
    else:
        minutes = int(os.environ.get("TM_CACHE_TTL_FUTURE_MINUTES", "1440"))
    return timedelta(minutes=minutes)
