"""T4: read one POS file into valid rows and rejects."""
from __future__ import annotations

import csv
import datetime as dt
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import parsing


@dataclass
class Batch:
    """The result of reading one POS file (given: don't change it)."""
    file_name: str
    rows: list[dict] = field(default_factory=list)       # valid, de-duplicated lines
    rejects: list[tuple[int, str]] = field(default_factory=list)   # (line_number, reason)
    rows_read: int = 0
    duplicates: int = 0


def load_catalog(landing_dir) -> dict[str, str]:
    """sku -> unit ('pcs' or 'kg'). Given."""
    with open(Path(landing_dir) / "catalog" / "products.csv", newline="", encoding="utf-8") as f:
        return {r["sku"].strip().upper(): r["unit"].strip() for r in csv.DictReader(f)}


def read_sales_file(path, business_date: dt.date, catalog: dict[str, str]) -> Batch:
    """T4. Read one POS file: valid de-duplicated rows, rejects with line numbers (DATASET.md §2)."""
    with open(Path(path), newline="", encoding="utf-8") as f:
        first = f.readline()
        f.seek(0)
        if ";" in first:
            delimiter = ";"
        else:
            delimiter = ","
        reader = csv.DictReader(f, delimiter=delimiter)
        batch = Batch(file_name=Path(path).name)

        seen = set()
        for r in reader:
            batch.rows_read += 1
            try:
                sold_at = parsing.parse_sold_at(r["sold_at"])
            except ValueError:
                batch.rejects.append((reader.line_num, "BAD_TIMESTAMP"))
                continue

            if business_date != parsing.business_date_of(sold_at):
                batch.rejects.append((reader.line_num, "WRONG_DATE"))
                continue

            word = r["sku"].replace(" ", "")
            sku = word.upper()
            if sku not in catalog:
                batch.rejects.append((reader.line_num, "UNKNOWN_SKU"))
                continue

            try:
                qty = parsing.parse_qty(r["qty"], catalog[sku])
            except ValueError:
                batch.rejects.append((reader.line_num, "BAD_QTY"))
                continue

            try:
                unit_price = parsing.parse_price(r["unit_price"])
            except ValueError:
                batch.rejects.append((reader.line_num, "BAD_PRICE"))
                continue

            try:
                discount = parsing.parse_discount(r["discount"])
            except ValueError:
                batch.rejects.append((reader.line_num, "BAD_DISCOUNT"))
                continue

            amount = qty * unit_price * (1 - discount)
            amount = amount.quantize(Decimal("0.01"), ROUND_HALF_UP)

            key = (r["receipt_id"], int(r["line_no"]))
            if key in seen:
                batch.duplicates += 1
                continue
            else:
                seen.add(key)

            row = {
                "receipt_id": r["receipt_id"],
                "line_no": int(r["line_no"]),
                "sold_at": sold_at,
                "sku": sku,
                "qty": qty,
                "unit_price": unit_price,
                "discount": discount,
                "amount": amount,
                "payment": r["payment"].upper()
            }
            batch.rows.append(row)

        return batch