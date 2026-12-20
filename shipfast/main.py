"""T10: the pipeline.

    python -m shipfast.main --data data --out out --api-url http://localhost:8000 --api-key dev-key [--dsn ...]
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

import pandas as pd

from .api import ApiClient
from .cleaning import clean_shipments, load_reference, read_shipments
from .events import delivery_metrics, read_events
from .load import load_shipments
from .report import carrier_report

DATETIME = "{:%Y-%m-%d %H:%M:%S}"
DATE = "{:%Y-%m-%d}"

# {column: format} for each file. Columns that aren't listed are written as they are.
CLEAN_FORMATS = {"created_at": DATETIME, "updated_at": DATETIME, "promised_date": DATE,
                 "weight_kg": "{:.3f}", "cost": "{:.2f}"}
METRICS_FORMATS = {"delivered_at": DATETIME, "transit_hours": "{:.2f}"}
REPORT_FORMATS = {"on_time_rate": "{:.4f}", "avg_transit_hours": "{:.2f}", "revenue_usd": "{:.2f}"}


def write_csv(df: pd.DataFrame, path: pathlib.Path, formats: dict[str, str]) -> None:
    """Write df to path. Each listed column becomes text in its format; empty values stay empty."""
    text = df.copy()
    for column, pattern in formats.items():
        values = ["" if pd.isna(value) else pattern.format(value) for value in df[column]]
        text[column] = pd.Series(values, index=df.index, dtype=object)
    text.to_csv(path, index=False, encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--api-url", required=True)
    ap.add_argument("--api-key", required=True)
    ap.add_argument("--dsn", help="optional: also load the clean shipments into PostgreSQL")
    a = ap.parse_args(argv)
    data = pathlib.Path(a.data)
    out = pathlib.Path(a.out)

    # 1. Read and clean the shipments
    carriers, cities = load_reference(data)
    raw = read_shipments(data / "shipments.csv")
    clean, rejects = clean_shipments(raw, carriers, cities)

    # 2. Read the events and compute the delivery metrics
    events, event_stats = read_events(data / "events")
    metrics = delivery_metrics(clean, events)

    # 3 and 4. Use the API for the report and the customers
    client = ApiClient(a.api_url, a.api_key)
    report = carrier_report(clean, metrics, carriers, client.get_rate)
    customers = client.get_all_customers()

    # 5. Load into PostgreSQL, only if a DSN was given
    if a.dsn:
        load_shipments(clean, a.dsn)

    # Write the 5 output files
    out.mkdir(parents=True, exist_ok=True)
    write_csv(clean, out / "clean_shipments.csv", CLEAN_FORMATS)
    write_csv(rejects, out / "rejects.csv", {})
    on_time = metrics["on_time"].map({True: "true", False: "false"})    # None stays empty
    write_csv(metrics.assign(on_time=on_time), out / "delivery_metrics.csv", METRICS_FORMATS)
    write_csv(report, out / "carrier_report.csv", REPORT_FORMATS)

    summary = {
        "rows_read": len(raw),
        "clean": len(clean),
        "rejected": len(rejects),
        "rejects_by_reason": {reason: int(n) for reason, n in rejects["reason"].value_counts().sort_index().items()},
        "events": event_stats,
        "customers": len(customers),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
