"""Unit tests for the staging steps and the data tests."""
import pandas as pd
import pytest

from src.quality.checks import (DataTestError, geonames_row_tests, run_row_tests,
                                stop_if_failed, usgs_row_tests)
from src.transform.staging import GEONAMES_COLUMNS, stage_geonames, stage_usgs


def usgs_raw_row(event_id, mag=4.5, updated=1000, lat=35.0, lon=33.0, depth=10.0,
                 event_type="earthquake", time=1675646254342):
    """One raw USGS row with the columns read_usgs_raw gives."""
    return {"id": event_id, "mag": mag, "magType": " MB ", "place": "10 km N of Paphos, Cyprus",
            "time": time, "updated": updated, "type": event_type, "status": "reviewed",
            "sig": 300, "longitude": lon, "latitude": lat, "depth": depth}


def geonames_raw_row(geoname_id, name, feature_class, feature_code, admin1="05",
                     population="0", dem="-9999", lat="33.9", lon="35.6"):
    """One raw GeoNames row, every value is text as in LB.txt."""
    row = dict.fromkeys(GEONAMES_COLUMNS, "")
    row.update({"geonameid": geoname_id, "name": name, "asciiname": name,
                "latitude": lat, "longitude": lon, "feature_class": feature_class,
                "feature_code": feature_code, "country_code": "LB", "admin1": admin1,
                "population": population, "dem": dem, "timezone": "Asia/Beirut",
                "modification_date": "2024-01-01"})
    return row


def test_stage_usgs_keeps_latest_version_of_a_duplicate():
    raw = pd.DataFrame([usgs_raw_row("us1", mag=4.5, updated=1000),
                        usgs_raw_row("us1", mag=4.7, updated=2000),
                        usgs_raw_row("us2")])
    staged = stage_usgs(raw)
    assert len(staged) == 2
    assert staged.loc[staged["event_id"] == "us1", "magnitude"].item() == 4.7
    assert staged["magnitude_type"].iloc[0] == "mb"        # stripped and lower case
    assert staged["region"].iloc[0] == "Cyprus"
    assert staged["event_year"].iloc[0] == 2023            # 1675646254342 ms is 6 Feb 2023
    assert staged["depth_is_default"].iloc[0] == 1


def test_stage_geonames_placeholders_become_missing():
    raw = pd.DataFrame([
        geonames_raw_row("1", "Mohafazat Mont-Liban", "A", "ADM1"),
        geonames_raw_row("2", "Jounieh", "P", "PPLA2", population="96315", dem="20"),
        geonames_raw_row("3", "Small village", "P", "PPL", admin1="00"),
    ])
    staged = stage_geonames(raw).set_index("geoname_id")
    assert staged.loc[2, "population"] == 96315
    assert pd.isna(staged.loc[3, "population"])          # 0 means unknown
    assert pd.isna(staged.loc[3, "dem_m"])               # -9999 means no data
    assert pd.isna(staged.loc[3, "admin1_code"])         # 00 means no governorate
    assert staged.loc[2, "governorate"] == "Mont-Liban"  # from the ADM1 row


def test_row_tests_quarantine_bad_rows_and_counts_add_up():
    raw = pd.DataFrame([
        usgs_raw_row("ok1"),
        usgs_raw_row("ok2"),
        usgs_raw_row("bad_mag", mag=None),
        usgs_raw_row("bad_area", lat=50.0),
        usgs_raw_row("blast", event_type="quarry blast"),
    ])
    staged = stage_usgs(raw)
    clean, quarantined, results = run_row_tests(
        staged, usgs_row_tests(2020, 2025), "stg_usgs_earthquakes", "usgs", "event_id")

    assert sorted(clean["event_id"]) == ["ok1", "ok2"]
    assert len(clean) + len(quarantined) == len(staged)
    reasons = dict(zip(quarantined["record_id"], quarantined["failed_tests"]))
    assert "usgs_required_fields_not_null" in reasons["bad_mag"]
    assert "usgs_magnitude_in_range" in reasons["bad_mag"]
    assert reasons["bad_area"] == "usgs_inside_study_area"
    assert reasons["blast"] == "usgs_event_type_is_earthquake"
    statuses = {r["test_name"]: r["status"] for r in results}
    assert statuses["usgs_event_id_unique"] == "pass"


def test_place_outside_lebanon_is_quarantined():
    raw = pd.DataFrame([geonames_raw_row("1", "Beirut", "P", "PPLC"),
                        geonames_raw_row("2", "Orontes River", "H", "STM", lat="36.05")])
    staged = stage_geonames(raw)
    clean, quarantined, _ = run_row_tests(
        staged, geonames_row_tests(), "stg_geonames_places", "geonames", "geoname_id")
    assert list(clean["place_name"]) == ["Beirut"]
    assert quarantined["failed_tests"].tolist() == ["geonames_inside_lebanon"]


def test_stop_test_failure_raises():
    results = [{"test_name": "fact_not_empty", "status": "fail"},
               {"test_name": "fact_event_id_unique", "status": "pass"}]
    with pytest.raises(DataTestError, match="fact_not_empty"):
        stop_if_failed(results)
