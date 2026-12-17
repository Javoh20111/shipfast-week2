import datetime as dt
from decimal import Decimal

import pytest

from shipfast.parsing import parse_amount, parse_date, parse_datetime, parse_weight, normalize_phone


# T1: parse_amount

@pytest.mark.parametrize("value", [None, "", "   ", "-", "N/A", "na", "NULL", "none"])
def test_amount_empty(value):
    assert parse_amount(value) is None


@pytest.mark.parametrize("value, expected", [
    ("1 250,50", "1250.50"),
    ("1 250,50", "1250.50"),       # non-breaking space
    ("$12.50", "12.50"),
    ("12,5", "12.50"),
    ("125,000 UZS", "125000.00"),
    ("1.250.000", "1250000.00"),
    ("1.250,50", "1250.50"),
    ("1,250.50", "1250.50"),
    ("-5 so'm", "-5.00"),
    (5, "5.00"),
    (Decimal("12.5"), "12.50"),
])
def test_amount_valid(value, expected):
    # str(), because Decimal("5") == Decimal("5.00") would hide missing decimals
    assert str(parse_amount(value)) == expected


@pytest.mark.parametrize("value", [
    "abc", "USD", "12.3456", "12,50,000", "1250,500", "12-50", True, 1.5, Decimal("12.345"),
])
def test_amount_invalid(value):
    with pytest.raises(ValueError):
        parse_amount(value)


# T2: parse_date

@pytest.mark.parametrize("value, expected", [
    ("2026-11-05", dt.date(2026, 11, 5)),
    ("05.11.2026", dt.date(2026, 11, 5)),
    ("11/05/2026", dt.date(2026, 11, 5)),
    (" 2026-11-05 ", dt.date(2026, 11, 5)),
    ("", None),
    (None, None),
])
def test_date_valid(value, expected):
    assert parse_date(value) == expected


@pytest.mark.parametrize("value", ["31.11.2026", "5.11.2026", "05-11-2026", "soon", "-"])
def test_date_invalid(value):
    with pytest.raises(ValueError):
        parse_date(value)


# T2: parse_datetime

@pytest.mark.parametrize("value", [None, "", "   "])
def test_datetime_empty(value):
    assert parse_datetime(value) is None


@pytest.mark.parametrize("value, expected", [
    # no zone: already Tashkent time
    ("2026-11-03 14:22", dt.datetime(2026, 11, 3, 14, 22)),
    ("2026-11-03 14:22:05", dt.datetime(2026, 11, 3, 14, 22, 5)),
    ("2026-11-03T14:22:05", dt.datetime(2026, 11, 3, 14, 22, 5)),
    ("03.11.2026 14:22", dt.datetime(2026, 11, 3, 14, 22)),
    ("11/03/2026 14:22", dt.datetime(2026, 11, 3, 14, 22)),
    (" 2026-11-03 14:22 ", dt.datetime(2026, 11, 3, 14, 22)),
    # with a zone: converted to Tashkent time
    ("2026-11-03T09:22:05Z", dt.datetime(2026, 11, 3, 14, 22, 5)),
    ("2026-11-03T14:22:05+03:00", dt.datetime(2026, 11, 3, 16, 22, 5)),
    ("2026-11-03T14:22:05+05:00", dt.datetime(2026, 11, 3, 14, 22, 5)),
    ("2026-11-03T14:00:00+05:30", dt.datetime(2026, 11, 3, 13, 30)),
    # the date changes too
    ("2026-11-03T22:30:00Z", dt.datetime(2026, 11, 4, 3, 30)),
    ("2026-11-03T22:00:00-04:00", dt.datetime(2026, 11, 4, 7, 0)),
    # Unix seconds
    ("1793697725", dt.datetime(2026, 11, 3, 14, 22, 5)),
])
def test_datetime_valid(value, expected):
    result = parse_datetime(value)
    assert result == expected
    assert result.tzinfo is None        # must be naive


@pytest.mark.parametrize("value", [
    "2026-11-03",                       # no time
    "31.11.2026 10:00",                 # impossible date
    "2026-11-03 25:00",                 # impossible time
    "2026-11-03T14:22:05+99:00",        # impossible offset
    "12345678",                         # 8 digits: too short for Unix seconds
    "yesterday",
    "-",
    1.5,
])
def test_datetime_invalid(value):
    with pytest.raises(ValueError):
        parse_datetime(value)


# T3: parse_weight

@pytest.mark.parametrize("value, expected", [
    (None, None),
    ("  ", None),
    ("1,5", 1.5),
    ("2.25 kg", 2.25),
    ("0.7KG", 0.7),
    ("331 G", 0.331),
    ("1.844", 1.844),       # 3 decimals, not thousands
    ("-2", -2.0),           # valid here, T4 rejects it
])
def test_weight_valid(value, expected):
    assert parse_weight(value) == expected


@pytest.mark.parametrize("value", ["heavy", "1.2.3", "5 lb", "kg", "1g5", 5])
def test_weight_invalid(value):
    with pytest.raises(ValueError):
        parse_weight(value)

# T3: normalize_phone

@pytest.mark.parametrize("value, expected", [
    # 12 digits, starting with 998
    ("+998 90 123 45 67", "+998901234567"),
    ("998901234567", "+998901234567"),
    # 9 digits
    ("90-123-45-67", "+998901234567"),
    ("(90) 123 4567", "+998901234567"),
    ("88-942-25-54", "+998889422554"),      # starts with 8, but only 9 digits
    ("99-890-12-34", "+998998901234"),      # starts with 998, but only 9 digits
    # 10 digits, starting with 8 (old format)
    ("8 90 123-45-67", "+998901234567"),
])
def test_phone_valid(value, expected):
    assert normalize_phone(value) == expected


@pytest.mark.parametrize("value", [
    None,
    "",
    "n/a",                  # no digits
    "12345",                # too short
    "+7 701 123 4567",      # 11 digits, Kazakh number
    "7 90 123-45-67",       # 10 digits, but doesn't start with 8
    "+997 90 123 45 67",    # 12 digits, but doesn't start with 998
    "+998 90 123 45 678",   # 13 digits, too long
])
def test_phone_invalid(value):
    assert normalize_phone(value) is None