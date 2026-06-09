"""Cache-key normalization, TTL tiering, and PostgreSQL repository functions."""

import hashlib
import json
import os
from datetime import date, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Engine

from . import db

EVENT_FIELDS = ("name", "date", "venue", "town", "country", "url", "price_range", "tm_id")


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


def get_cached_events(engine: Engine, fingerprint: str, now: datetime) -> dict | None:
    """Reconstruct the tool response from a fresh cached search, or None on miss."""
    with engine.connect() as conn:
        search_row = conn.execute(
            select(db.searches.c.id, db.searches.c.note).where(
                db.searches.c.fingerprint == fingerprint,
                db.searches.c.expires_at > now,
            )
        ).first()
        if search_row is None:
            return None
        rows = conn.execute(
            select(*[db.events.c[f] for f in EVENT_FIELDS])
            .select_from(
                db.search_events.join(db.events, db.search_events.c.event_id == db.events.c.id)
            )
            .where(db.search_events.c.search_id == search_row.id)
            .order_by(db.search_events.c.position)
        ).all()
    events = [dict(zip(EVENT_FIELDS, row)) for row in rows]
    if not events:
        return {"events": [], "note": search_row.note}
    return {"events": events, "count": len(events)}


def store_search(
    engine: Engine,
    fingerprint: str,
    norm: dict,
    events: list[dict],
    note: str | None,
    now: datetime,
) -> None:
    """Upsert events by tm_id and refresh the search row plus its join rows."""
    if any(not event.get("tm_id") for event in events):
        return  # cannot reconstruct the response exactly without stable ids

    expires_at = now + compute_ttl(norm["start"])
    with engine.begin() as conn:
        event_ids = []
        for event in events:
            stmt = pg_insert(db.events).values(
                **{f: event.get(f) for f in EVENT_FIELDS}, updated_at=now
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=[db.events.c.tm_id],
                set_={
                    **{
                        f: stmt.excluded[f]
                        for f in EVENT_FIELDS
                        if f != "tm_id"
                    },
                    "updated_at": now,
                },
            ).returning(db.events.c.id)
            event_ids.append(conn.execute(stmt).scalar_one())

        search_stmt = pg_insert(db.searches).values(
            fingerprint=fingerprint,
            location=norm["location"],
            latitude=norm["latitude"],
            longitude=norm["longitude"],
            radius_km=norm["radius_km"],
            start_date=norm["start"],
            end_date=norm["end"],
            category=norm["category"],
            keyword=norm["keyword"],
            result_limit=norm["limit"],
            note=note,
            fetched_at=now,
            expires_at=expires_at,
        )
        search_stmt = search_stmt.on_conflict_do_update(
            index_elements=[db.searches.c.fingerprint],
            set_={"note": note, "fetched_at": now, "expires_at": expires_at},
        ).returning(db.searches.c.id)
        search_id = conn.execute(search_stmt).scalar_one()

        conn.execute(delete(db.search_events).where(db.search_events.c.search_id == search_id))
        if event_ids:
            conn.execute(
                db.search_events.insert(),
                [
                    {"search_id": search_id, "event_id": event_id, "position": position}
                    for position, event_id in enumerate(event_ids)
                ],
            )
