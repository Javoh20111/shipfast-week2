"""T1–T3: parsing helpers. Rules: TASKS.md and DATASET.md."""
from __future__ import annotations
import re

import datetime as dt
from decimal import Decimal

EMPTY_VALUES = {"", "-", "n/a", "na", "null", "none"}
MONEY_NOISE = re.compile(r"\s|\$|so'm|som|uzs|usd|kzt", re.IGNORECASE)
CENT = Decimal("0.01")
TASHKENT = dt.timezone(dt.timedelta(hours=5))

def _normalize_number(text: str):
    decimal_sep = thousands_sep = None

    if "." in text and "," in text:
        if text.rfind(".") > text.rfind(","):
            decimal_sep, thousands_sep = ".", ","
        else:
            decimal_sep, thousands_sep = ",", "."
    elif "." in text or "," in text:
        sep = "." if "." in text else ","
        digits_after = len(text) - text.rfind(sep) - 1

        if text.count(sep) == 1 and digits_after != 3:
            decimal_sep = sep
        else:
            thousands_sep = sep

    whole, decimals = text, ""
    if decimal_sep:
        whole, decimals = text.rsplit(decimal_sep, 1)
        if not re.fullmatch(r"[0-9]{1,2}", decimals):
            raise ValueError(f"invalid decimals: {text!r}")

    if thousands_sep:
        pattern = r"[0-9]{1,3}(" + re.escape(thousands_sep) + r"[0-9]{3})+"
    else:
        pattern = r"[0-9]+"
    if not re.fullmatch(pattern, whole):
        raise ValueError(f"invalid number: {text!r}")

    if thousands_sep:
        whole = whole.replace(thousands_sep, "")
    return f"{whole}.{decimals}" if decimals else whole


def parse_amount(value) -> Decimal | None:
    """T1. A money string (or int/Decimal) -> Decimal with exactly 2 decimals, None if empty, ValueError if invalid."""
    if value is None:
        return None
    if isinstance(value, (int, Decimal)) and not isinstance(value, bool):
        amount = Decimal(value)
        if not amount.is_finite() or amount != amount.quantize(CENT):
            raise ValueError(f"invalid amount: {value!r}")
        return amount.quantize(CENT)

    if not isinstance(value, str):
        raise ValueError(f"unsupported type: {value!r}")

    text = value.strip()
    if text.lower() in EMPTY_VALUES:
        return None

    text = MONEY_NOISE.sub("", text)

    negative = text.startswith("-")
    if negative:
        text = text[1:]

    number = _normalize_number(text)

    amount = Decimal(number).quantize(CENT)
    return -amount if negative else amount



def parse_datetime(value) -> dt.datetime | None:
    """T2. Any supported timestamp -> NAIVE datetime in Tashkent local time (UTC+5). None if empty."""
    # Step 4:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"unsupported type: {value!r}")

    text = value.strip()
    if text == "":
        return None

    # Step 5: Unix seconds
    if re.fullmatch(r"[0-9]{9,11}", text):
        moment = dt.datetime.fromtimestamp(int(text), tz=TASHKENT)
        return moment.replace(tzinfo=None)

    # Step 6:
    m = re.fullmatch(r"([0-9./-]{10})[ T]([0-9]{2}:[0-9]{2}(?::[0-9]{2})?)(Z|[+-][0-9]{2}:[0-9]{2})?", text,)
    if not m:
        raise ValueError(f"invalid datetime: {value!r}")
    date_part, time_part, zone = m.groups()

    # Step 7:
    day = parse_date(date_part)
    time = dt.time(*[int(part) for part in time_part.split(":")])
    moment = dt.datetime.combine(day, time)

    if zone is None:
        return moment
    
    if zone == "Z":
        offset = dt.timedelta(0)
    else:
        offset = dt.timedelta(hours=int(zone[1:3]), minutes=int(zone[4:6]))
        if zone[0] == "-":
            offset = -offset

    moment = moment.replace(tzinfo=dt.timezone(offset))
    return moment.astimezone(TASHKENT).replace(tzinfo=None)

def parse_date(value) -> dt.date | None:
    """T2. YYYY-MM-DD, DD.MM.YYYY or MM/DD/YYYY -> date. None if empty."""
    # Step 1:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"unsupported type: {value!r}")

    text = value.strip()
    if text == "":
        return None

    # Step 2:
    if m := re.fullmatch(r"([0-9]{4})-([0-9]{2})-([0-9]{2})", text):
        year, month, day = m.groups()
    elif m := re.fullmatch(r"([0-9]{2})\.([0-9]{2})\.([0-9]{4})", text):
        day, month, year = m.groups()
    elif m := re.fullmatch(r"([0-9]{2})/([0-9]{2})/([0-9]{4})", text):
        month, day, year = m.groups()
    else:
        raise ValueError(f"invalid date: {value!r}")

    # Step 3
    return dt.date(int(year), int(month), int(day))


def parse_weight(value) -> float | None:
    """T3. '1.5', '1,5', '2.25 kg', '1500g' -> kilograms rounded to 3 decimals. None if empty."""
    # Step 1
    if value is None: 
        return None
    if not isinstance(value, str):
        raise ValueError(f"unsupported type: {value!r}")

    text = value.strip()
    if text == '':
        return None

    # Step 2
    m = re.fullmatch(r"(-?[0-9]+(?:[.,][0-9]+)?)\s*(kg|g)?", text, re.IGNORECASE)
    if not m:
        raise ValueError(f"invalid weight: {value!r}")

    number, units = m.groups()

    weight = float(number.replace(",", "."))
    if units in ("g", "G"):
        weight = weight/1000

    return round(weight, 3)



def normalize_phone(value) -> str | None:
    """T3. Any Uzbek phone spelling -> '+998XXXXXXXXX', or None if it isn't a valid Uzbek number."""
    if value is None: 
        return None
    if not isinstance(value, str):
        return None

    digits = re.sub(r"[^0-9]", "", value)
    length = len(digits)


    if length == 9:
        return (f"+998{digits}")
    elif length == 10 and digits.startswith("8"):
        return (f"+99{digits}")
    elif length == 12 and digits.startswith("998"):
        return (f"+{digits}")
    else:
        return None