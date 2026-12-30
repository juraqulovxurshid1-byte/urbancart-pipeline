"""T3: parse the POS values. Every function raises ValueError for a value it can't accept."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Tashkent")


def parse_sold_at(text: str) -> dt.datetime:
    """'2026-12-05 14:40:47', '05.12.2026 14:40:47' (Tashkent), '2026-12-05T09:40:47Z',
    '2026-12-05T14:40:47+05:00'  ->  timezone-aware datetime in Asia/Tashkent."""
    if len(text) not in [19,20,25]:
        raise ValueError("wrong length")

    patterns = ["%Y-%m-%d %H:%M:%S", "%d.%m.%Y %H:%M:%S", "%Y-%m-%dT%H:%M:%S%z"]
    for p in patterns:
        try:
            moment = dt.datetime.strptime(text, p)
            if not moment.tzinfo:
                aware = moment.replace(tzinfo=TZ)
            else:
                aware = moment.astimezone(TZ)
            return aware
        except ValueError:
            continue
    raise ValueError("nothing matched")


def business_date_of(ts: dt.datetime) -> dt.date:
    """The business day of a timestamp: it runs from 04:00 to 03:59:59 next day, Tashkent time."""
    local = ts.astimezone(TZ)
    earlier = local - dt.timedelta(hours=4)
    return earlier.date()

def parse_decimal(text: str) -> Decimal:
    """'12500' -> 12500, '0,848' -> 0.848, '-2' -> -2. Anything else -> ValueError."""
    number = text
    if text.startswith("-"):
        number = text[1:]

    number = number.replace(",", ".")
    parts = number.split(".")

    if len(parts) > 2:
        raise ValueError("bad number: " + text)

    for p in parts:
        if not p.isdigit():
            raise ValueError("bad number: " + text)
        for ch in p:
            if ch not in "0123456789":
                raise ValueError("bad number: " + text)

    return Decimal(text.replace(",", "."))

def parse_qty(text: str, unit: str) -> Decimal:
    """Not 0; a whole number when unit == 'pcs'. Negative = refund."""
    value = parse_decimal(text)
    if value == 0:
        raise ValueError("0 is not allowed")
    if unit == "pcs":
        if value % 1 == 0:
            return value
        else:
            raise ValueError("Expected whole number")

    return value

def parse_price(text: str) -> Decimal:
    """Greater than 0."""
    price = parse_decimal(text)
    if price <= 0:
        raise ValueError("Must be greater than 0")
    return price

def parse_discount(text: str) -> Decimal:
    """'' -> 0, '0.15' / '0,15' / '15%' -> 0.15. Must be >= 0 and < 1."""
    if not text:
        return Decimal("0")
    if text.endswith("%"):
        val = text[:-1]
        dec_val = parse_decimal(val)
        discount = dec_val/100
    else:
        discount = parse_decimal(text)

    if discount < 0 or discount >= 1:
        raise ValueError("Out of range")
    return discount