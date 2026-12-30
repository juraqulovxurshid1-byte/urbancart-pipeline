"""T1-T2: find the POS files of a business day and decide whether enough stores have arrived."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import csv

def list_sales_files(landing_dir, business_date: dt.date) -> dict[str, Path]:
    """T1. {store_id: path} of the files that count for this business day (DATASET.md §2)."""
    folder = Path(landing_dir)/"sales"/str(business_date)

    best_file = {}
    best_version = {}

    if folder.exists():
        for file in folder.iterdir():
            if file.suffix.lower() != ".csv":
                continue

            if file.stat().st_size == 0:
                continue

            parts = file.stem.upper().split("_V")
            store_id = parts[0]
            if not store_id.startswith("S") or not store_id[1:].isdigit():
                continue
            if len(parts) == 1:
                version = 1
            else:
                version = int(parts[1])

            if store_id not in best_version or version > best_version[store_id]:
                best_version[store_id] = version
                best_file[store_id] = file

    return best_file

def expected_stores(landing_dir, business_date: dt.date) -> list[str]:
    """T2. Sorted ids of the stores that are open on this business day (landing/stores.csv)."""
    file = Path(landing_dir)/"stores.csv"
    with open(file, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        expected = []
        for row in reader:
            open_day = dt.date.fromisoformat(row["opened_on"])
            if open_day <= business_date:
                if not row["closed_on"] or business_date < dt.date.fromisoformat(row["closed_on"]):
                    expected.append(row["store_id"])


        return sorted(expected)


def sales_ready(landing_dir, business_date: dt.date, min_share: float) -> bool:
    """T2. True when files from at least `min_share` of the expected stores have arrived."""
    expected = expected_stores(landing_dir, business_date)
    found = list_sales_files(landing_dir, business_date)

    if not expected:
        return True

    counter = 0
    for s in expected:
        if s in found:
            counter += 1

    share = counter / len(expected)

    return share >= min_share