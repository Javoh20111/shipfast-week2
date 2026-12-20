"""Tests for T9. They need a PostgreSQL database and are skipped without one:

    SHIPFAST_TEST_DSN=postgresql://user:password@localhost:5432/dbname pytest -q

They only touch rows whose id starts with "TEST-".
"""
import datetime as dt
import os
from decimal import Decimal

import pandas as pd
import psycopg
import pytest

from shipfast.load import COLUMNS, load_shipments

DSN = os.environ.get("SHIPFAST_TEST_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="SHIPFAST_TEST_DSN is not set")

NOON = dt.datetime(2026, 11, 3, 12, 0)
LATER = NOON + dt.timedelta(seconds=1)
EARLIER = NOON - dt.timedelta(seconds=1)


def frame(*changes):
    """A clean DataFrame with one row per dict of changes."""
    base = {"shipment_id": "TEST-1", "customer_phone": "+998901234567", "carrier_code": "SWF",
            "origin_city": "Tashkent", "dest_city": "Bukhara", "created_at": NOON,
            "promised_date": dt.date(2026, 11, 5), "weight_kg": 1.5, "cost": Decimal("125000.50"),
            "currency": "UZS", "status": "created", "updated_at": NOON}
    return pd.DataFrame([{**base, **change} for change in changes], columns=COLUMNS)


def stored():
    with psycopg.connect(DSN) as conn:
        return conn.execute("SELECT * FROM shipfast.shipments WHERE shipment_id LIKE 'TEST-%' "
                            "ORDER BY shipment_id").fetchall()


@pytest.fixture(autouse=True)
def no_test_rows():
    def delete():
        with psycopg.connect(DSN) as conn:
            conn.execute("DELETE FROM shipfast.shipments WHERE shipment_id LIKE 'TEST-%'")

    load_shipments(frame(), DSN)        # no rows: only creates the table
    delete()
    yield
    delete()


def test_insert_keeps_every_value():
    load_shipments(frame({}), DSN)
    assert stored() == [("TEST-1", "+998901234567", "SWF", "Tashkent", "Bukhara", NOON, dt.date(2026, 11, 5),
                         Decimal("1.500"), Decimal("125000.50"), "UZS", "created", NOON)]


def test_empty_values_become_null():
    load_shipments(frame({"customer_phone": None, "promised_date": None},
                         {"shipment_id": "TEST-2", "customer_phone": float("nan"), "promised_date": pd.NaT}), DSN)
    assert [(row[1], row[6]) for row in stored()] == [(None, None), (None, None)]


def test_loading_twice_changes_nothing():
    data = frame({}, {"shipment_id": "TEST-2"})
    load_shipments(data, DSN)
    before = stored()
    load_shipments(data, DSN)
    assert len(before) == 2
    assert stored() == before


def test_newer_version_updates_every_column():
    load_shipments(frame({}), DSN)
    new = {"customer_phone": None, "carrier_code": "ORZ", "origin_city": "Nukus", "dest_city": "Samarkand",
           "created_at": EARLIER, "promised_date": None, "weight_kg": 2.0, "cost": Decimal("9.99"),
           "currency": "USD", "status": "delivered", "updated_at": LATER}
    load_shipments(frame(new), DSN)
    assert stored() == [("TEST-1", *new.values())]


@pytest.mark.parametrize("updated_at", [EARLIER, NOON])
def test_older_or_same_version_is_ignored(updated_at):
    load_shipments(frame({}), DSN)
    load_shipments(frame({"status": "lost", "updated_at": updated_at}), DSN)
    assert [row[10] for row in stored()] == ["created"]


def test_an_error_loads_nothing():
    with pytest.raises(psycopg.Error):
        load_shipments(frame({}, {"shipment_id": "TEST-2", "status": None}), DSN)
    assert stored() == []
