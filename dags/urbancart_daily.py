"""
UrbanCart daily sales pipeline (Week 3).

Every day at 06:00 Tashkent time, load yesterday's POS files into the warehouse, check the data
quality, publish the mart and write the daily report. Requirements: TASKS.md, T8-T10.

Tasks:   [wait_for_sales, create_tables] >> load_sales >> check_quality >> build_daily_summary >> write_report

Useful imports (Airflow 3):
    import pendulum
    from airflow.sdk import DAG, task, Variable
    from airflow.exceptions import AirflowFailException
    from airflow.providers.standard.sensors.python import PythonSensor
    from airflow.providers.postgres.hooks.postgres import PostgresHook

Your pipeline code is the `urbancart` package in include/ (it's on PYTHONPATH):
    from urbancart import files, transform, warehouse, report
"""
from __future__ import annotations

# TODO: T8-T10. Remember: no work at the top level of this file, only the DAG definition.
from airflow.sdk import DAG, task, Variable
import pendulum
from datetime import timedelta
from airflow.providers.standard.sensors.python import PythonSensor

def get_business_date(logical_date):
    local = logical_date.in_timezone("Asia/Tashkent")
    day = local.date()
    business_date = day - timedelta(days=1)
    return business_date

def is_sales_ready(logical_date):
    from urbancart import files
    business_date = get_business_date(logical_date)
    landing_dir = Variable.get("urbancart_landing_dir", default="/opt/airflow/data/landing")
    min_share = float(Variable.get("urbancart_min_store_share", default=0.8))
    return files.sales_ready(landing_dir,business_date,min_share)


with DAG(
    dag_id="urbancart_daily",
    schedule="0 6 * * *",
    start_date=pendulum.datetime(2026, 12, 2, tz="Asia/Tashkent"),
    end_date=pendulum.datetime(2026, 12, 15, 6, tz="Asia/Tashkent"),
    catchup=True,
    max_active_runs=1,
    default_args={
        "owner": "data-team",
        "retries": 2,
        "retry_delay": timedelta(minutes=5)
    },
    tags=["urbancart"],
):
    @task
    def create_tables():
        from airflow.providers.postgres.hooks.postgres import PostgresHook
        from urbancart import warehouse

        hook = PostgresHook(postgres_conn_id="urbancart_dw")
        conn = hook.get_conn()
        warehouse.create_tables(conn)
    create = create_tables()

    sensor = PythonSensor(
        task_id="wait_for_sales",
        python_callable= is_sales_ready,
        mode="reschedule",
        poke_interval=timedelta(minutes=10),
        timeout=timedelta(hours=3),
    )

    @task
    def load_sales(logical_date=None):
        from urbancart import files, transform

        business_date = get_business_date(logical_date)
        landing_dir = Variable.get("urbancart_landing_dir", default="/opt/airflow/data/landing")
        found = files.list_sales_files(landing_dir, business_date)
        expected = files.expected_stores(landing_dir, business_date)
        catalog = transform.load_catalog(landing_dir)

        batches = {}
        for store_id in found:
            if store_id in expected:
                batches[store_id] = transform.read_sales_file(found[store_id], business_date, catalog)
        print(len(batches))

        from urbancart import warehouse
        from airflow.providers.postgres.hooks.postgres import PostgresHook
        hook = PostgresHook(postgres_conn_id="urbancart_dw")
        conn = hook.get_conn()
        warehouse.load_sales(conn, business_date, batches)

        total = 0
        for batch in batches.values():
            total += len(batch.rows)

        return {"business_date": str(business_date), "stores": len(batches), "rows_loaded": total}
    load = load_sales()

    @task
    def check_quality(logical_date=None):
        from airflow.providers.postgres.hooks.postgres import PostgresHook
        from urbancart import warehouse
        from airflow.exceptions import AirflowFailException

        business_date = get_business_date(logical_date)
        max_reject_rate = float(Variable.get("urbancart_max_reject_rate", default=0.05))

        hook = PostgresHook(postgres_conn_id="urbancart_dw")
        conn = hook.get_conn()
        problems = warehouse.check_quality(conn, business_date, max_reject_rate)

        if problems:
            raise AirflowFailException(f"Problems: {problems}")
    check = check_quality()

    @task
    def build_daily_summary(logical_date=None):
        from airflow.providers.postgres.hooks.postgres import PostgresHook
        from urbancart import warehouse

        business_date = get_business_date(logical_date)
        hook = PostgresHook(postgres_conn_id="urbancart_dw")
        conn = hook.get_conn()
        warehouse.build_daily_summary(conn, business_date)
    build = build_daily_summary()

    @task
    def write_report(logical_date=None):
        import json
        from pathlib import Path
        from urbancart import files, report
        from airflow.providers.postgres.hooks.postgres import PostgresHook

        business_date = get_business_date(logical_date)
        landing_dir = Variable.get("urbancart_landing_dir", default="/opt/airflow/data/landing")
        reports_dir = Variable.get("urbancart_reports_dir", default="/opt/airflow/reports")
        found = files.list_sales_files(landing_dir, business_date)
        expected = files.expected_stores(landing_dir, business_date)
        hook = PostgresHook(postgres_conn_id="urbancart_dw")
        conn = hook.get_conn()
        result = report.build_report(conn, business_date, expected, found)

        folder = Path(reports_dir)
        folder.mkdir(parents=True, exist_ok=True)

        path = folder / f"{business_date}.json"

        with open(path, "w", encoding="utf-8") as f:
            json.dump(result,f)
    write = write_report()

    [create, sensor] >> load >> check >> build >> write