"""
A few public examples. The grader has many more, on a hidden dataset. Add your own tests here.

    pip install -r requirements-dev.txt
    PYTHONPATH=include pytest -q                                  # Windows: set PYTHONPATH=include

The database tests run when URBANCART_TEST_DSN is set (they wipe the `urbancart` schema!), e.g. with
`docker compose up -d`:
    URBANCART_TEST_DSN="host=localhost port=5434 dbname=urbancart user=urbancart password=urbancart"
"""
import datetime as dt
import os
from decimal import Decimal
from pathlib import Path

import pytest

from urbancart import files, parsing, transform, warehouse, report

LANDING = Path(__file__).resolve().parents[1] / "data" / "landing"
D = dt.date.fromisoformat


# ---------------------------------------------------------------- T1-T2
def test_versions_and_part_files():
    found = files.list_sales_files(LANDING, D("2026-12-06"))
    assert found["S07"].name == "S07_v2.csv"          # a corrected re-upload
    assert "S04" not in found                          # only S04.csv.part exists: still uploading


def test_expected_stores_new_store():
    assert "S12" not in files.expected_stores(LANDING, D("2026-12-03"))
    assert "S12" in files.expected_stores(LANDING, D("2026-12-04"))


def test_expected_stores_closed_store():
    assert "S13" not in files.expected_stores(LANDING, D("2026-12-08"))
    assert "S13" in files.expected_stores(LANDING, D("2026-12-07"))


def test_sales_ready():
    assert files.sales_ready(LANDING, D("2026-12-06"), 0.8) is True
    assert files.sales_ready(LANDING, D("2026-12-06"), 1.0) is False

def test_sales_ready_no_stores():
    assert files.sales_ready(LANDING, D("2020-01-01"), 0.8) is True

# ---------------------------------------------------------------- T3
def test_parse_sold_at_formats():
    want = dt.datetime(2026, 12, 5, 14, 40, 47, tzinfo=parsing.TZ)
    assert parsing.parse_sold_at("2026-12-05 14:40:47") == want
    assert parsing.parse_sold_at("05.12.2026 14:40:47") == want
    assert parsing.parse_sold_at("2026-12-05T09:40:47Z") == want
    assert parsing.parse_sold_at("2026-12-05T09:40:47Z").utcoffset() == dt.timedelta(hours=5)
    with pytest.raises(ValueError):
        parsing.parse_sold_at("yesterday")


def test_business_date_after_midnight():
    assert parsing.business_date_of(parsing.parse_sold_at("2026-12-06 01:30:00")) == D("2026-12-05")
    assert parsing.business_date_of(parsing.parse_sold_at("2026-12-06 04:00:00")) == D("2026-12-06")


def test_numbers():
    assert parsing.parse_decimal("0,848") == Decimal("0.848")
    assert parsing.parse_discount("15%") == Decimal("0.15")
    assert parsing.parse_discount("") == 0
    with pytest.raises(ValueError):
        parsing.parse_qty("1.5", "pcs")
    with pytest.raises(ValueError):
        parsing.parse_price("0")

def test_business_date_from_utc():
    result =  parsing.business_date_of(dt.datetime(2026, 12, 5, 23, 30, tzinfo=dt.timezone.utc))
    assert result == D("2026-12-06")

# ---------------------------------------------------------------- T4
def test_read_eu_file():
    catalog = transform.load_catalog(LANDING)
    b = transform.read_sales_file(LANDING / "sales" / "2026-12-05" / "S07.csv", D("2026-12-05"), catalog)
    assert b.file_name == "S07.csv"
    assert b.rows_read == len(b.rows) + len(b.rejects) + b.duplicates
    first = b.rows[0]
    assert first["sold_at"] == dt.datetime(2026, 12, 5, 14, 40, 47, tzinfo=parsing.TZ)
    assert isinstance(first["amount"], Decimal)


def test_reexported_lines_are_wrong_date():
    catalog = transform.load_catalog(LANDING)
    b = transform.read_sales_file(LANDING / "sales" / "2026-12-06" / "S10.csv", D("2026-12-06"), catalog)
    assert (2, "WRONG_DATE") in b.rejects

def test_duplicates_skipped():
    catalog = transform.load_catalog(LANDING)
    b = transform.read_sales_file(LANDING / "sales" / "2026-12-05" / "S02.csv", D("2026-12-05"), catalog)
    assert b.file_name == "S02.csv"
    assert b.rows_read == len(b.rows) + len(b.rejects) + b.duplicates
    assert b.duplicates == 3
    assert len(b.rows) == 1053

# ---------------------------------------------------------------- T5 (needs a database)
DSN = os.environ.get("URBANCART_TEST_DSN")


@pytest.mark.skipif(not DSN, reason="set URBANCART_TEST_DSN to run the database tests")
def test_load_sales_twice_no_duplicates():
    import psycopg2
    conn = psycopg2.connect(DSN)
    with conn.cursor() as cur:
        cur.execute("DROP SCHEMA IF EXISTS urbancart CASCADE")
    conn.commit()
    warehouse.create_tables(conn)
    day = D("2026-12-05")
    catalog = transform.load_catalog(LANDING)
    batches = {s: transform.read_sales_file(p, day, catalog)
               for s, p in files.list_sales_files(LANDING, day).items() if s in files.expected_stores(LANDING, day)}
    warehouse.load_sales(conn, day, batches)
    warehouse.load_sales(conn, day, batches)                      # a retry must not duplicate anything
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM urbancart.sales_lines WHERE business_date = %s", (day,))
        assert cur.fetchone()[0] == sum(len(b.rows) for b in batches.values())
    conn.close()

# ---------------------------------------------------------------- T6

@pytest.mark.skipif(not DSN, reason="set URBANCART_TEST_DSN to run the database tests")
def test_summary_includes_empty_store():
    import psycopg2
    conn = psycopg2.connect(DSN)
    with conn.cursor() as cur:
        cur.execute("DROP SCHEMA IF EXISTS urbancart CASCADE")
    conn.commit()
    warehouse.create_tables(conn)
    day = D("2026-12-05")
    catalog = transform.load_catalog(LANDING)
    s01 = transform.read_sales_file(LANDING / "sales" / "2026-12-05" / "S01.csv", day, catalog)
    s02 = transform.read_sales_file(LANDING / "sales" / "2026-12-05" / "S02.csv", day, catalog)

    s02.rows = []
    warehouse.load_sales(conn, day, {"S01": s01, "S02": s02})

    warehouse.build_daily_summary(conn, day)
    warehouse.build_daily_summary(conn, day)

    with conn.cursor() as cur:
        cur.execute("SELECT store_id, receipts, net_amount "
                    "FROM urbancart.daily_store_sales "
                    "ORDER BY store_id"
        )
        result = cur.fetchall()
        assert result == [("S01", 309, Decimal("102047038.97")),('S02', 0, Decimal('0.00'))]
    conn.close()

# ---------------------------------------------------------------- T7

@pytest.mark.skipif(not DSN, reason="set URBANCART_TEST_DSN to run the database tests")
def test_quality_and_report():
    import psycopg2
    conn = psycopg2.connect(DSN)
    with conn.cursor() as cur:
        cur.execute("DROP SCHEMA IF EXISTS urbancart CASCADE")
    conn.commit()
    warehouse.create_tables(conn)
    day = D("2026-12-05")
    catalog = transform.load_catalog(LANDING)
    s01 = transform.read_sales_file(LANDING / "sales" / "2026-12-05" / "S01.csv", day, catalog)
    s02 = transform.read_sales_file(LANDING / "sales" / "2026-12-05" / "S02.csv", day, catalog)

    warehouse.load_sales(conn, day, {"S01": s01, "S02": s02})
    warehouse.build_daily_summary(conn, day)

    assert warehouse.check_quality(conn, day, 0.05) == []
    assert warehouse.check_quality(conn, day, 0.0105) == ['HIGH_REJECTS:S01']
    assert warehouse.check_quality(conn, D("2020-01-01"), 0.04) == ['NO_DATA']
    result = report.build_report(conn, day, ["S01", "S02", "S04"], {})
    assert result["missing_stores"] == ["S04"]
    conn.close()