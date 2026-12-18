import datetime as dt
from decimal import Decimal

import pandas as pd
import pytest

from shipfast.cleaning import CLEAN_COLUMNS, clean_shipments

CARRIERS = [{"code": "SWF", "active": True}, {"code": "OLD", "active": False}]
CITIES = {"Tashkent": ["toshkent", "ташкент"], "Nukus": ["нукус"]}

GOOD = {
    "shipment_id": "SF-1", "customer_phone": "90-123-45-67", "carrier_code": " swf ",
    "origin_city": " ТАШКЕНТ ", "dest_city": "nukus", "created_at": "03.11.2026 14:22",
    "promised_date": "2026-11-05", "weight_kg": "1500g", "cost": "$12.50", "currency": " usd ",
    "status": " In-Transit ", "updated_at": "2026-11-04 10:00:00",
}


def run(*changes):
    """Clean a table with one row per argument: GOOD plus the given changes."""
    raw = pd.DataFrame([{**GOOD, **change} for change in changes], columns=CLEAN_COLUMNS)
    return clean_shipments(raw, CARRIERS, CITIES)


def test_values_are_converted():
    clean, rejects = run({})
    assert list(clean.columns) == CLEAN_COLUMNS
    assert clean.iloc[0].to_dict() == {
        "shipment_id": "SF-1", "customer_phone": "+998901234567", "carrier_code": "SWF",
        "origin_city": "Tashkent", "dest_city": "Nukus", "created_at": dt.datetime(2026, 11, 3, 14, 22),
        "promised_date": dt.date(2026, 11, 5), "weight_kg": 1.5, "cost": Decimal("12.50"), "currency": "USD",
        "status": "in_transit", "updated_at": dt.datetime(2026, 11, 4, 10, 0),
    }
    assert rejects.empty


@pytest.mark.parametrize("change, reason", [
    ({"shipment_id": "  "}, "MISSING_ID"),
    ({"created_at": ""}, "BAD_DATE"),
    ({"created_at": "31.11.2026 10:00"}, "BAD_DATE"),
    ({"promised_date": "soon"}, "BAD_DATE"),
    ({"weight_kg": ""}, "BAD_WEIGHT"),
    ({"weight_kg": "heavy"}, "BAD_WEIGHT"),
    ({"weight_kg": "-2"}, "BAD_WEIGHT"),
    ({"cost": "n/a"}, "BAD_COST"),
    ({"cost": "free"}, "BAD_COST"),
    ({"cost": "0"}, "BAD_COST"),
    ({"carrier_code": "XXX"}, "UNKNOWN_CARRIER"),
    ({"origin_city": "Tashkentt"}, "UNKNOWN_CITY"),
    ({"dest_city": ""}, "UNKNOWN_CITY"),
    ({"status": "deliverd"}, "BAD_STATUS"),
    # two problems: only the first reason counts
    ({"weight_kg": "heavy", "dest_city": "Paris"}, "BAD_WEIGHT"),
])
def test_rejects(change, reason):
    clean, rejects = run(change)
    assert clean.empty
    assert list(rejects.columns) == ["row", "shipment_id", "reason"]
    assert rejects["reason"].tolist() == [reason]


def test_optional_values_stay_none():
    clean, _ = run({"customer_phone": "n/a", "promised_date": ""})
    assert clean.loc[0, "customer_phone"] is None
    assert clean.loc[0, "promised_date"] is None


def test_inactive_carrier_and_canceled_are_valid():
    clean, _ = run({"carrier_code": "old", "status": "Canceled"})
    assert clean.loc[0, "carrier_code"] == "OLD"
    assert clean.loc[0, "status"] == "cancelled"


def test_latest_version_wins_in_any_file_order():
    clean, rejects = run({"status": "lost", "updated_at": "2026-11-09 10:00:00"},
                         {"shipment_id": " SF-1 ", "status": "created"})
    assert clean["status"].tolist() == ["lost"]
    assert rejects.empty                # old versions are dropped silently


def test_tie_later_row_wins():
    clean, _ = run({"status": "delivered"}, {"status": "lost"})
    assert clean["status"].tolist() == ["lost"]


def test_invalid_latest_version_rejects_the_shipment():
    clean, rejects = run({}, {"cost": "", "updated_at": "2026-11-09 10:00:00"})
    assert clean.empty
    assert rejects.to_dict("records") == [{"row": 2, "shipment_id": "SF-1", "reason": "BAD_COST"}]


def test_sorting_and_original_row_numbers():
    clean, rejects = run({"shipment_id": "SF-9"}, {"shipment_id": "SF-5", "cost": ""},
                         {"shipment_id": ""}, {"shipment_id": "SF-2"})
    assert clean["shipment_id"].tolist() == ["SF-2", "SF-9"]
    assert rejects["row"].tolist() == [2, 3]


def test_empty_input():
    clean, rejects = run()
    assert list(clean.columns) == CLEAN_COLUMNS
    assert clean.empty and rejects.empty
