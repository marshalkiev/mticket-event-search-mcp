import json
from pathlib import Path

from ticketmaster_mcp.models import Event, event_from_raw

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "sample_response.json").read_text()
)
EVENTS = FIXTURE["_embedded"]["events"]


def test_maps_full_event():
    event = event_from_raw(EVENTS[0])
    assert event == Event(
        name="Radiohead Live",
        date="2026-07-01T20:00:00",
        venue="Mercedes-Benz Arena",
        town="Berlin",
        country="Germany",
        url="https://www.ticketmaster.com/event/radiohead",
        price_range="45.0-120.0 EUR",
        tm_id="vvG1zZ9rad1ohead",
    )


def test_maps_event_without_time_or_price():
    event = event_from_raw(EVENTS[1])
    assert event.date == "2026-07-05"
    assert event.price_range is None


def test_handles_missing_venue():
    event = event_from_raw({"name": "Mystery Show"})
    assert event.venue is None
    assert event.town is None
    assert event.country is None


def test_handles_missing_name():
    event = event_from_raw({})
    assert event.name == "Unknown event"


def test_extracts_tm_id():
    assert event_from_raw(EVENTS[1]).tm_id == "vvG1zZ90penA1r"


def test_tm_id_none_when_missing():
    assert event_from_raw({"name": "Mystery Show"}).tm_id is None


def test_falls_back_to_datetime_when_no_local_date():
    raw = {"name": "X", "dates": {"start": {"dateTime": "2026-08-01T10:00:00Z"}}}
    assert event_from_raw(raw).date == "2026-08-01T10:00:00Z"
