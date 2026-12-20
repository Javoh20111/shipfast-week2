"""Tests for T8."""
import datetime as dt
from decimal import Decimal

import pandas as pd

from shipfast.report import REPORT_COLUMNS, carrier_report

CARRIERS = [{"code": "SWF", "name": "Swift"}, {"code": "ORZ", "name": "Orzu"}]
DAY = dt.datetime(2026, 11, 3, 23, 30)


def make(shipments):
    """(clean, metrics) from (carrier, status, cost, currency, transit_hours, on_time) tuples."""
    clean, metrics = [], []
    for n, (carrier, status, cost, currency, hours, on_time) in enumerate(shipments):
        clean.append({"shipment_id": f"SF-{n}", "carrier_code": carrier, "created_at": DAY,
                      "cost": Decimal(cost), "currency": currency, "status": status})
        metrics.append({"shipment_id": f"SF-{n}", "transit_hours": hours, "on_time": on_time,
                        "delivered_at": None if hours is None else DAY + dt.timedelta(hours=hours)})
    return (pd.DataFrame(clean, columns=["shipment_id", "carrier_code", "created_at", "cost", "currency", "status"]),
            pd.DataFrame(metrics, columns=["shipment_id", "delivered_at", "transit_hours", "on_time"], dtype=object))


def get_rate(day, currency):
    return {"USD": 1.0, "UZS": 12800.0}[currency]


def test_all_columns():
    clean, metrics = make([
        ("SWF", "delivered", "10.50", "USD", 10.0, True),
        ("SWF", "delivered", "12800", "UZS", 20.0, True),
        ("SWF", "in_transit", "1", "USD", 30.55, False),
        ("SWF", "delivered", "1", "USD", 40.0, None),        # delivered, but no promised date
        ("SWF", "lost", "1", "USD", None, None),
    ])
    report = carrier_report(clean, metrics, CARRIERS, get_rate)
    assert list(report.columns) == REPORT_COLUMNS
    assert report.iloc[1].tolist() == ["SWF", "Swift", 5, 4, 0.6667, 25.14, 14.5]


def test_every_carrier_is_listed_and_sorted():
    clean, metrics = make([("SWF", "created", "5", "USD", None, None)])
    report = carrier_report(clean, metrics, CARRIERS, get_rate)
    assert report["carrier_code"].tolist() == ["ORZ", "SWF"]
    assert report.iloc[0].tolist() == ["ORZ", "Orzu", 0, 0, None, None, 0.0]


def test_cancelled_shipments_are_excluded():
    clean, metrics = make([("SWF", "cancelled", "5", "USD", 10.0, True)])
    report = carrier_report(clean, metrics, CARRIERS, get_rate)
    assert report.iloc[1].tolist() == ["SWF", "Swift", 0, 0, None, None, 0.0]


def test_no_shipments_at_all():
    clean, metrics = make([])
    report = carrier_report(clean, metrics, CARRIERS, get_rate)
    assert report["shipments"].tolist() == [0, 0]


def test_rate_uses_the_creation_date():
    clean, metrics = make([("SWF", "delivered", "100", "UZS", 48.0, True)])
    calls = []

    def rate(day, currency):
        calls.append((day, currency))
        return 3.0

    report = carrier_report(clean, metrics, CARRIERS, rate)
    assert calls == [(dt.date(2026, 11, 3), "UZS")]
    assert report.loc[1, "revenue_usd"] == 33.33
