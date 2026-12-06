"""Build the star schema and load it into SQLite.

Loading is a full refresh inside one transaction: the rows of every
warehouse table are deleted and inserted again. A second run on the same raw
data gives exactly the same tables, and a load that fails half way is rolled
back, so the tables of the previous run stay as they were.
"""
import hashlib
import sqlite3
from pathlib import Path

import pandas as pd

from src import config
from src.transform.joins import check_row_count
from src.transform.rules import PLACE_CODE_LABELS

SCHEMA_PATH = Path(__file__).with_name("schema.sql")

FACT_COLUMNS = [
    "event_id", "date_key", "place_key", "region_key", "event_time_utc", "magnitude",
    "magnitude_type", "magnitude_class", "depth_km", "depth_is_default", "latitude",
    "longitude", "distance_km", "distance_band", "place_text", "significance",
]

PLACE_COLUMNS = [
    "place_key", "place_name", "ascii_name", "feature_code", "feature_label",
    "governorate", "latitude", "longitude", "population", "elevation_m",
]

# Tables compared between two runs to prove that a re-run changes nothing
DATA_TABLES = ["stg_usgs_earthquakes", "stg_geonames_places", "quarantine",
               "dim_date", "dim_place", "dim_region", "fact_earthquake"]


# Building the tables

def build_dim_date(start_year, end_year):
    """One row per calendar day of the study period."""
    days = pd.date_range(f"{start_year}-01-01", f"{end_year}-12-31", freq="D")
    return pd.DataFrame({
        "date_key": days.strftime("%Y%m%d").astype(int),
        "full_date": days.strftime("%Y-%m-%d"),
        "year": days.year,
        "quarter": days.quarter,
        "month": days.month,
        "month_name": days.month_name(),
        "day": days.day,
        "day_of_week": days.day_name(),
    })


def build_dim_place(populated_places):
    """One row per Lebanese populated place."""
    dim = populated_places.rename(columns={"geoname_id": "place_key"})
    dim["place_key"] = dim["place_key"].astype("int64")
    dim["feature_label"] = dim["feature_code"].map(PLACE_CODE_LABELS)
    return dim[PLACE_COLUMNS].sort_values("place_key").reset_index(drop=True)


def build_dim_region(quakes):
    """One row per region name. Keys follow the alphabetical order of the names."""
    names = sorted(quakes["region"].unique())
    return pd.DataFrame({"region_key": range(1, len(names) + 1), "region_name": names})


def build_fact(quakes, dim_region):
    """One row per earthquake, with the keys of its date, place and region."""
    fact = quakes.merge(dim_region, left_on="region", right_on="region_name", how="left")
    check_row_count("earthquakes to dim_region", len(quakes), len(fact))
    fact["date_key"] = fact["event_time_utc"].dt.strftime("%Y%m%d").astype(int)
    fact["event_time_utc"] = fact["event_time_utc"].dt.strftime("%Y-%m-%d %H:%M:%S")
    return fact[FACT_COLUMNS].sort_values("event_id").reset_index(drop=True)


# Writing to SQLite

def connect(db_path=config.WAREHOUSE_PATH):
    """Open the database and create the tables that do not exist yet."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    return conn


def datetimes_to_text(df):
    """SQLite has no date type, so dates are stored as text."""
    df = df.copy()
    for column in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[column]):
            df[column] = df[column].dt.strftime("%Y-%m-%d %H:%M:%S")
    return df


def insert_rows(conn, table, df):
    """Insert a DataFrame with one executemany call. Missing values become NULL."""
    columns = ", ".join(df.columns)
    marks = ", ".join("?" for _ in df.columns)
    values = df.astype(object).where(df.notna(), None)
    conn.executemany(f"INSERT INTO {table} ({columns}) VALUES ({marks})",
                     values.itertuples(index=False, name=None))


def save_staging(tables, db_path=config.WAREHOUSE_PATH):
    """Write the staging tables. Each one is replaced on every run."""
    conn = connect(db_path)
    try:
        for name, df in tables.items():
            datetimes_to_text(df).to_sql(name, conn, if_exists="replace", index=False)
    finally:
        conn.close()


def load_warehouse(tables, db_path=config.WAREHOUSE_PATH):
    """Full refresh of the warehouse tables in one transaction.

    tables is a dict {table name: DataFrame} in the order of insertion:
    dimensions first, then the fact table. Rows are deleted in the reverse
    order so the foreign keys are never broken.
    """
    conn = connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        with conn:  # commit at the end, or roll back everything on an error
            for table in reversed(list(tables)):
                conn.execute(f"DELETE FROM {table}")
            for table, df in tables.items():
                insert_rows(conn, table, df)
    finally:
        conn.close()


def count_rows(table, db_path=config.WAREHOUSE_PATH):
    """Number of rows of a table in the database."""
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


def fingerprint(db_path=config.WAREHOUSE_PATH, tables=DATA_TABLES):
    """A short checksum of the content of the data tables.

    Each table is read, sorted on all its columns and turned into CSV text.
    Two runs that give the same tables give the same fingerprint.
    """
    digest = hashlib.sha256()
    conn = sqlite3.connect(db_path)
    try:
        for table in tables:
            df = pd.read_sql_query(f"SELECT * FROM {table}", conn)
            df = df.sort_values(list(df.columns)).reset_index(drop=True)
            digest.update(table.encode())
            digest.update(df.to_csv(index=False).encode())
    finally:
        conn.close()
    return digest.hexdigest()[:16]
