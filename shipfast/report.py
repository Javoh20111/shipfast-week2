"""T8: carrier report."""
from __future__ import annotations

import pandas as pd

REPORT_COLUMNS = ["carrier_code", "carrier_name", "shipments", "delivered", "on_time_rate",
                  "avg_transit_hours", "revenue_usd"]


def carrier_report(clean: pd.DataFrame, metrics: pd.DataFrame, carriers: list[dict], get_rate) -> pd.DataFrame:
    """T8. One row per carrier in carriers.json, sorted by carrier_code. get_rate(date, currency) -> float."""
    # Cancelled shipments don't count in any column
    active = clean[clean["status"] != "cancelled"]

    # Add delivered_at, transit_hours and on_time to each shipment
    table = active.merge(metrics, on="shipment_id", how="left")

    rows = []
    for carrier in carriers:
        code = carrier["code"].strip().upper()
        shipments = table[table["carrier_code"] == code]

        delivered = shipments[shipments["delivered_at"].notna()]
        on_time = shipments["on_time"].dropna()
        hours = delivered["transit_hours"]

        revenue = 0.0
        for row in shipments.to_dict("records"):
            rate = get_rate(row["created_at"].date(), row["currency"])
            revenue += float(row["cost"]) / rate

        rows.append({
            "carrier_code": code,
            "carrier_name": carrier["name"],
            "shipments": len(shipments),
            "delivered": len(delivered),
            "on_time_rate": round(float(on_time.sum()) / len(on_time), 4) if len(on_time) else None,
            "avg_transit_hours": round(float(hours.sum()) / len(hours), 2) if len(hours) else None,
            "revenue_usd": round(revenue, 2),
        })

    report = pd.DataFrame(rows, columns=REPORT_COLUMNS)
    # dtype=object keeps None as None
    for column in ["on_time_rate", "avg_transit_hours"]:
        report[column] = pd.Series([row[column] for row in rows], dtype=object)
    return report.sort_values("carrier_code", ignore_index=True)
