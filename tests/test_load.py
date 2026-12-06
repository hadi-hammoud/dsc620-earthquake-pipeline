"""Unit tests for the star schema load."""
import sqlite3

import pandas as pd
import pytest

from src.load.warehouse import (build_dim_date, build_dim_region, build_fact,
                                fingerprint, load_warehouse)


def small_warehouse():
    """A tiny star schema: 2 days, 1 place, 1 region, 2 earthquakes."""
    dim_date = build_dim_date(2024, 2024)
    dim_place = pd.DataFrame([{"place_key": 1, "place_name": "Tyre", "ascii_name": "Tyre",
                               "feature_code": "PPLA2", "feature_label": "seat of a district",
                               "governorate": "Liban-Sud", "latitude": 33.27,
                               "longitude": 35.20, "population": 135204, "elevation_m": None}])
    quakes = pd.DataFrame({
        "event_id": ["a", "b"],
        "event_time_utc": pd.to_datetime(["2024-03-01 10:00", "2024-07-15 23:59"], utc=True),
        "region": ["Cyprus", "Cyprus"], "place_key": [1, 1], "magnitude": [4.2, 5.1],
        "magnitude_type": ["mb", "mww"], "magnitude_class": ["Light (4.0 to 4.9)",
                                                            "Moderate (5.0 to 5.9)"],
        "depth_km": [10.0, 22.5], "depth_is_default": [1, 0], "latitude": [34.5, 34.7],
        "longitude": [32.5, 32.9], "distance_km": [250.3, 230.1],
        "distance_band": ["200 to 500 km", "200 to 500 km"], "place_text": ["x", "y"],
        "significance": [280, 400],
    })
    dim_region = build_dim_region(quakes)
    fact = build_fact(quakes, dim_region)
    quarantine = pd.DataFrame(columns=["source", "record_id", "failed_tests", "record_json"])
    return {"dim_date": dim_date, "dim_place": dim_place, "dim_region": dim_region,
            "fact_earthquake": fact, "quarantine": quarantine}


def table_counts(db_path):
    conn = sqlite3.connect(db_path)
    try:
        return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ["dim_date", "dim_place", "dim_region", "fact_earthquake"]}
    finally:
        conn.close()


def test_dim_date_has_one_row_per_day():
    dim = build_dim_date(2024, 2024)
    assert len(dim) == 366                      # 2024 is a leap year
    assert dim["date_key"].iloc[0] == 20240101
    assert dim["date_key"].is_unique


def test_loading_twice_gives_the_same_tables(tmp_path):
    db_path = tmp_path / "test.db"
    tables = ["dim_date", "dim_place", "dim_region", "fact_earthquake", "quarantine"]
    load_warehouse(small_warehouse(), db_path)
    first = (table_counts(db_path), fingerprint(db_path, tables))
    load_warehouse(small_warehouse(), db_path)
    second = (table_counts(db_path), fingerprint(db_path, tables))
    assert first == second
    assert first[0]["fact_earthquake"] == 2


def test_failed_load_keeps_the_previous_tables(tmp_path):
    db_path = tmp_path / "test.db"
    load_warehouse(small_warehouse(), db_path)

    broken = small_warehouse()
    broken["fact_earthquake"].loc[0, "place_key"] = 999   # no such place: foreign key error
    with pytest.raises(sqlite3.IntegrityError):
        load_warehouse(broken, db_path)

    counts = table_counts(db_path)
    assert counts["fact_earthquake"] == 2 and counts["dim_place"] == 1
