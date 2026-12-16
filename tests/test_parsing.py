import pytest
import datetime as dt
from shipfast.parsing import parse_amount, parse_date

@pytest.mark.parametrize("value, expected",[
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