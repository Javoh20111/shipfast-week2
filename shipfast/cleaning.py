"""T4: shipment cleaning."""
from __future__ import annotations

import json
import pathlib

import pandas as pd

from .parsing import normalize_phone, parse_amount, parse_date, parse_datetime, parse_weight  # noqa: F401

CLEAN_COLUMNS = ["shipment_id", "customer_phone", "carrier_code", "origin_city", "dest_city", "created_at", "promised_date", "weight_kg", "cost", "currency", "status", "updated_at"]
REJECT_COLUMNS = ["row", "shipment_id", "reason"]
VALID_STATUSES = {"created", "in_transit", "delivered", "cancelled", "lost"}


def load_reference(data_dir) -> tuple[list[dict], dict]:
    """Given: returns (carriers, cities) from carriers.json and cities.json."""
    d = pathlib.Path(data_dir)
    carriers = json.loads((d / "carriers.json").read_text(encoding="utf-8"))["carriers"]
    cities = json.loads((d / "cities.json").read_text(encoding="utf-8"))
    return carriers, cities


def read_shipments(path) -> pd.DataFrame:
    """Given: every column as a string, empty cells as "" (not NaN)."""
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")


def _build_city_lookup(cities: dict) -> dict[str, str]:
    """Every spelling (canonical name and aliases, case-folded) -> the canonical name."""
    lookup = {}
    for name, aliases in cities.items():
        for spelling in [name, *aliases]:
            lookup[spelling.strip().casefold()] = name
    return lookup


def _normalize_status(value: str) -> str:
    status = value.strip().lower().replace("-", "_").replace(" ", "_")
    return "cancelled" if status == "canceled" else status


def _clean_row(row: dict, carrier_codes: set[str], city_lookup: dict[str, str]) -> tuple[dict | None, str | None]:
    """Validate one row. Returns (clean values, None) or (None, the first reject reason)."""
    try:
        created_at = parse_datetime(row["created_at"])
        promised_date = parse_date(row["promised_date"])
    except ValueError:
        return None, "BAD_DATE"
    if created_at is None:              # an empty promised_date is fine
        return None, "BAD_DATE"

    try:
        weight = parse_weight(row["weight_kg"])
    except ValueError:
        return None, "BAD_WEIGHT"
    if weight is None or weight <= 0:
        return None, "BAD_WEIGHT"

    try:
        cost = parse_amount(row["cost"])
    except ValueError:
        return None, "BAD_COST"
    if cost is None or cost <= 0:
        return None, "BAD_COST"

    carrier = row["carrier_code"].strip().upper()
    if carrier not in carrier_codes:
        return None, "UNKNOWN_CARRIER"

    origin = city_lookup.get(row["origin_city"].strip().casefold())
    dest = city_lookup.get(row["dest_city"].strip().casefold())
    if origin is None or dest is None:
        return None, "UNKNOWN_CITY"

    status = _normalize_status(row["status"])
    if status not in VALID_STATUSES:
        return None, "BAD_STATUS"

    return {
        "shipment_id": row["shipment_id"],
        "customer_phone": normalize_phone(row["customer_phone"]),
        "carrier_code": carrier,
        "origin_city": origin,
        "dest_city": dest,
        "created_at": created_at,
        "promised_date": promised_date,
        "weight_kg": weight,
        "cost": cost,
        "currency": row["currency"].strip().upper(),
        "status": status,
        "updated_at": parse_datetime(row["updated_at"]),
    }, None


def clean_shipments(raw: pd.DataFrame, carriers: list[dict], cities: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """T4. Returns (clean, rejects). See TASKS.md for the exact rules, columns and order."""
    # Step 1: number the rows, then split off the ones without an id
    df = raw.copy()
    df["row"] = range(1, len(df) + 1)
    df["shipment_id"] = df["shipment_id"].str.strip()

    no_id = df["shipment_id"] == ""
    missing = df[no_id]
    df = df[~no_id]

    # Step 2: keep the latest version; if updated_at is the same, the later row wins
    df = df.sort_values(["updated_at", "row"], ascending=False).drop_duplicates(subset=["shipment_id"], keep="first")

    # Step 3: validate and convert each kept row
    carrier_codes = {carrier["code"].strip().upper() for carrier in carriers}
    city_lookup = _build_city_lookup(cities)

    clean_rows = []
    reject_rows = [{"row": n, "shipment_id": "", "reason": "MISSING_ID"} for n in missing["row"]]
    for row in df.to_dict("records"):
        values, reason = _clean_row(row, carrier_codes, city_lookup)
        if reason:
            reject_rows.append({"row": row["row"], "shipment_id": row["shipment_id"], "reason": reason})
        else:
            clean_rows.append(values)

    # Step 4: build the two results
    clean = pd.DataFrame(clean_rows, columns=CLEAN_COLUMNS)
    for column in ["customer_phone", "promised_date"]:
        clean[column] = pd.Series([values[column] for values in clean_rows], dtype=object)
    clean = clean.sort_values("shipment_id", ignore_index=True)

    rejects = pd.DataFrame(reject_rows, columns=REJECT_COLUMNS).astype({"row": int})
    rejects = rejects.sort_values("row", ignore_index=True)
    return clean, rejects
