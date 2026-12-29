"""T7: the daily report that operations reads every morning."""
from __future__ import annotations

import datetime as dt


def build_report(conn, business_date: dt.date, expected: list[str], files: dict) -> dict:
    """T7. The report dict of DATASET.md §5."""
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT store_id, rows_loaded, rows_rejected, duplicates "
                        "FROM urbancart.load_audit "
                        "WHERE business_date = %s "
                        "ORDER BY store_id",
                        (business_date,)
            )
            rows = cur.fetchall()
            loaded_stores = []
            total_loaded = 0
            total_rejected = 0
            total_duplicates = 0
            for store_id, rows_loaded, rows_rejected, duplicates in rows:
                loaded_stores.append(store_id)
                total_loaded += rows_loaded
                total_rejected += rows_rejected
                total_duplicates += duplicates

            missing_stores = []
            for store_id in sorted(expected):
                if store_id not in loaded_stores:
                    missing_stores.append(store_id)

            cur.execute("SELECT reason, COUNT(*) "
                        "FROM urbancart.rejects "
                        "WHERE business_date = %s "
                        "GROUP BY reason "
                        "ORDER BY reason ",
                        (business_date,)
            )
            reason_rows = cur.fetchall()
            rejects_by_reason = {}
            for reason, count in reason_rows:
                rejects_by_reason[reason] = count

            cur.execute("SELECT "
                        "COALESCE(SUM(net_amount), 0) "
                        "FROM urbancart.daily_store_sales "
                        "WHERE business_date = %s ",
                        (business_date,)
            )
            total = cur.fetchone()[0]
            text = f"{total:.2f}"

            ignored_files = []
            for store_id, path in files.items():
                if store_id not in expected:
                    ignored_files.append(path.name)
            conn.commit()
            return {'loaded_stores': loaded_stores, 'rows_loaded': total_loaded,
                    'rows_rejected': total_rejected, 'duplicates': total_duplicates,
                    'business_date': business_date.isoformat(), 'expected_stores': sorted(expected),
                    'missing_stores': missing_stores, 'rejects_by_reason': rejects_by_reason,
                    'ignored_files': sorted(ignored_files), 'net_amount': text
            }

    except Exception:
        conn.rollback()
        raise