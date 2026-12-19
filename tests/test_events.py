import datetime as dt
import json

import pandas as pd
import pytest

from shipfast.events import delivery_metrics, read_events

GOOD = {"event_id": "E1", "shipment_id": "SF-1", "type": "delivered", "ts": "2026-11-11T04:00:00Z"}


def test_bad_lines_and_duplicates(tmp_path):
    lines = [
        json.dumps(GOOD),
        "   ",                                                # blank
        '{"event_id": "E2", "shipm',                          # broken JSON
        "42",                                                 # not an object
        json.dumps({**GOOD, "event_id": "", "type": ""}),     # two empty fields
        json.dumps({**GOOD, "event_id": "E3", "ts": "  "}),   # only spaces
        json.dumps(GOOD),                                     # duplicate
    ]
    (tmp_path / "a.jsonl").write_text("\n".join(lines), encoding="utf-8")

    events, stats = read_events(tmp_path)

    assert stats == {"files": 1, "lines": 6, "bad_lines": 4, "duplicates": 1, "events": 1}
    assert str(events.loc[0, "ts"]) == "2026-11-11 09:00:00"


# T6: delivery metrics

CREATED = dt.datetime(2026, 11, 3, 10, 0)


def metrics_for(times, status="in_transit", promised=dt.date(2026, 11, 5)):
    """Metrics of one shipment with a delivered event at each of the given times."""
    clean = pd.DataFrame([{"shipment_id": "SF-1", "created_at": CREATED, "promised_date": promised,
                           "status": status}])
    events = pd.DataFrame([{"event_id": f"E{n}", "shipment_id": "SF-1", "type": "delivered", "ts": ts}
                           for n, ts in enumerate(times)], columns=["event_id", "shipment_id", "type", "ts"])
    return delivery_metrics(clean, events).iloc[0].to_dict()


def test_earliest_event_not_before_creation():
    result = metrics_for([dt.datetime(2026, 11, 5, 9, 0), dt.datetime(2026, 11, 4, 12, 30),
                          dt.datetime(2026, 11, 3, 9, 59)])
    assert result == {"shipment_id": "SF-1", "delivered_at": dt.datetime(2026, 11, 4, 12, 30),
                      "transit_hours": 26.5, "on_time": True}


def test_event_exactly_at_creation_counts():
    assert metrics_for([CREATED])["transit_hours"] == 0


@pytest.mark.parametrize("ts, expected", [
    (dt.datetime(2026, 11, 5, 23, 59), True),
    (dt.datetime(2026, 11, 6, 0, 1), False),
])
def test_on_time_compares_dates(ts, expected):
    assert metrics_for([ts])["on_time"] is expected


def test_no_promised_date():
    result = metrics_for([dt.datetime(2026, 11, 4, 10, 0)], promised=None)
    assert result["transit_hours"] == 24
    assert result["on_time"] is None


@pytest.mark.parametrize("times, status", [
    ([], "delivered"),                                  # no event: the status doesn't matter
    ([dt.datetime(2026, 11, 4, 10, 0)], "cancelled"),   # cancelled: the event doesn't matter
])
def test_not_delivered_is_none(times, status):
    assert metrics_for(times, status) == {"shipment_id": "SF-1", "delivered_at": None,
                                          "transit_hours": None, "on_time": None}
