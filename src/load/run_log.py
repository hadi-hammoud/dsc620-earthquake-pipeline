"""Run log: one row per pipeline run and the results of every data test."""
import pandas as pd

from src import config
from src.load.warehouse import connect, insert_rows

RUN_COLUMNS = [
    "run_id", "started_at_utc", "finished_at_utc", "status", "extraction",
    "usgs_extracted", "usgs_duplicates", "usgs_quarantined", "usgs_loaded",
    "geonames_extracted", "geonames_duplicates", "geonames_quarantined",
    "places_loaded", "warnings", "fingerprint", "message",
]


def save_test_results(run_id, results, db_path=config.WAREHOUSE_PATH):
    """Append the data test results of this run."""
    if not results:
        return
    df = pd.DataFrame(results)
    df.insert(0, "run_id", run_id)
    conn = connect(db_path)
    try:
        with conn:
            insert_rows(conn, "etl_test_results", df)
    finally:
        conn.close()


def save_run(run, db_path=config.WAREHOUSE_PATH):
    """Append one row to etl_run_log. Counts that a failed run never reached stay empty."""
    conn = connect(db_path)
    try:
        with conn:
            insert_rows(conn, "etl_run_log", pd.DataFrame([run], columns=RUN_COLUMNS))
    finally:
        conn.close()


def last_success_fingerprint(db_path=config.WAREHOUSE_PATH):
    """Fingerprint of the last successful run, or None before the first one."""
    if not db_path.exists():
        return None
    conn = connect(db_path)
    try:
        row = conn.execute(
            "SELECT fingerprint FROM etl_run_log WHERE status = 'success' "
            "ORDER BY run_id DESC LIMIT 1").fetchone()
    finally:
        conn.close()
    return row[0] if row else None
