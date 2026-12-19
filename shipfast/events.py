"""T5–T6: tracking events and delivery metrics."""
from __future__ import annotations

import pandas as pd
from pathlib import Path
import json
from .parsing import parse_datetime


def read_events(folder) -> tuple[pd.DataFrame, dict]:
    """T5. Read every *.jsonl file in folder -> (events DataFrame, stats dict)."""
    stats = {"files": 0, "lines": 0, "bad_lines": 0, "duplicates": 0, "events": 0}
    seen = set()
    rows = list()
    FIELDS = ["event_id", "shipment_id", "type", "ts"]

    for path in sorted(Path(folder).glob("*.jsonl")):
        stats['files'] = stats['files'] + 1
        with open(path, 'r', encoding="utf-8") as f:
            for line in f:
                # skip blanks
                line = line.strip()
                if line == '':
                    continue
                stats['lines'] = stats['lines'] + 1

                # skip broken lines and count it
                try:
                    event = json.loads(line)
                except json.JSONDecodeError as e:
                    stats['bad_lines'] = stats['bad_lines'] + 1
                    continue

                if not isinstance(event, dict):
                    stats['bad_lines'] += 1
                    continue

                # check empty values and skip
                if not all(str(event.get(field) or "").strip() for field in FIELDS):
                    stats['bad_lines'] += 1
                    continue

                # check ts
                try:
                    event["ts"] = parse_datetime(event["ts"])
                except ValueError:
                    stats['bad_lines'] += 1
                    continue

                # check duplicates
                if not event.get('event_id') in seen:
                    seen.add(event.get('event_id'))
                    rows.append(event)
                else:
                    stats['duplicates'] += 1
                    continue

    # create df
    df = pd.DataFrame(rows, columns=FIELDS)
    events = df.sort_values(by=['ts', 'event_id'], ignore_index=True)
    stats['events'] = len(events)
    return events, stats



def delivery_metrics(clean: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """T6. One row per clean shipment: shipment_id, delivered_at, transit_hours, on_time."""
    # Keep delivered events
    delivered = events[events["type"] == "delivered"]

    # Merge two dataframes
    delivered = pd.merge(
        delivered, 
        clean[["shipment_id", "created_at"]], 
        on='shipment_id'
    )

    # Keep rows where ts is after created_at
    delivered = delivered[delivered['ts'] >= delivered['created_at']]

    # keep earliest ts 
    first = delivered.groupby('shipment_id', as_index=False)['ts'].min()

    # Add the delivery time to every clean shipment
    table = pd.merge(clean, first, on='shipment_id', how='left')

    # Go row by row and fill the 3 columns
    rows = []
    for row in table.to_dict("records"):
        delivered_at = row["ts"]
        transit_hours = None
        on_time = None

        if pd.isna(delivered_at) or row["status"] == "cancelled":
            delivered_at = None
        else:
            transit_hours = round((delivered_at - row["created_at"]).total_seconds() / 3600, 2)
            if row["promised_date"] is not None:
                on_time = delivered_at.date() <= row["promised_date"]

        rows.append({
            "shipment_id": row["shipment_id"],
            "delivered_at": delivered_at,
            "transit_hours": transit_hours,
            "on_time": on_time,
        })

    # Build the table; dtype=object keeps None as None
    columns = ["shipment_id", "delivered_at", "transit_hours", "on_time"]
    metrics = pd.DataFrame(rows, columns=columns, dtype=object)
    return metrics.sort_values("shipment_id", ignore_index=True)


if __name__ == "__main__":
    from .cleaning import clean_shipments, load_reference, read_shipments

    carriers, cities = load_reference("data")
    raw = read_shipments("data/shipments.csv")
    clean, rejects = clean_shipments(raw, carriers, cities)

    events, stats = read_events("data/events")
    print(stats)
    print(events.head())

    metrics = delivery_metrics(clean, events)
    print(len(metrics))
    print(metrics.head())
