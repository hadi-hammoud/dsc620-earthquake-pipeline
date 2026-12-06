"""Data tests that run on every pipeline run.

Every test has a severity:
  quarantine: the rows that fail are set aside in the quarantine table, with the reason
  warn: the failures are counted and written to the log, the rows are kept
  stop: the run stops, because loading would give a wrong warehouse

Row tests look at each row of a staging table. Each one is a function that
returns True for the rows that fail. Table tests look at a whole table and
give the number of failures.
"""
import logging

import pandas as pd

from src import config

log = logging.getLogger(__name__)

KNOWN_MAGNITUDE_TYPES = {"mb", "mwr", "mww", "mwc", "mwb", "mw", "ms", "ml", "md",
                         "mb_lg", "mlg", "mh", "mi", "mwp"}
FEATURE_CLASSES = {"A", "H", "L", "P", "R", "S", "T", "U", "V"}


class DataTestError(Exception):
    """A test with severity stop failed."""


def usgs_row_tests(start_year, end_year):
    """Row tests for stg_usgs_earthquakes: (name, severity, reason, test)."""
    return [
        ("usgs_required_fields_not_null", "quarantine",
         "event id, time, magnitude or coordinates is missing",
         lambda df: df[["event_id", "event_time_utc", "magnitude",
                        "latitude", "longitude"]].isna().any(axis=1)),
        ("usgs_event_type_is_earthquake", "quarantine",
         "event type is not earthquake",
         lambda df: df["event_type"] != "earthquake"),
        ("usgs_magnitude_in_range", "quarantine",
         "magnitude is not between 4.0 and 10.0",
         lambda df: ~df["magnitude"].between(config.MIN_MAGNITUDE, 10.0)),
        ("usgs_inside_study_area", "quarantine",
         "epicentre is outside the study area",
         lambda df: ~(df["latitude"].between(config.MIN_LATITUDE, config.MAX_LATITUDE)
                      & df["longitude"].between(config.MIN_LONGITUDE, config.MAX_LONGITUDE))),
        ("usgs_depth_in_range", "quarantine",
         "depth is not between -10 and 700 km",
         lambda df: df["depth_km"].notna() & ~df["depth_km"].between(-10, 700)),
        ("usgs_year_in_study_period", "quarantine",
         "event year is outside the study period",
         lambda df: ~df["event_year"].between(start_year, end_year)),
        ("usgs_magnitude_type_accepted", "warn",
         "magnitude type is not a known USGS type",
         lambda df: ~df["magnitude_type"].isin(KNOWN_MAGNITUDE_TYPES)),
        ("usgs_region_recognized", "warn",
         "place text did not match a known region",
         lambda df: df["region"] == "Other"),
        ("usgs_place_text_complete", "warn",
         "place text has a ? where USGS lost a non English letter",
         lambda df: df["place_text"].str.contains("?", regex=False, na=False)),
        ("usgs_event_id_unique", "stop",
         "event id appears more than once",
         lambda df: df["event_id"].notna() & df["event_id"].duplicated(keep=False)),
    ]


def geonames_row_tests():
    """Row tests for stg_geonames_places: (name, severity, reason, test)."""
    return [
        ("geonames_required_fields_not_null", "quarantine",
         "id, name, coordinates or feature class is missing",
         lambda df: df[["geoname_id", "place_name", "latitude", "longitude",
                        "feature_class"]].isna().any(axis=1)),
        ("geonames_inside_lebanon", "quarantine",
         "coordinates are outside the Lebanon box",
         lambda df: ~(df["latitude"].between(config.LEBANON_MIN_LAT, config.LEBANON_MAX_LAT)
                      & df["longitude"].between(config.LEBANON_MIN_LON, config.LEBANON_MAX_LON))),
        ("geonames_feature_class_accepted", "quarantine",
         "feature class is not a GeoNames class",
         lambda df: ~df["feature_class"].isin(FEATURE_CLASSES)),
        ("geonames_timezone_is_beirut", "warn",
         "time zone is not Asia/Beirut",
         lambda df: df["timezone"] != "Asia/Beirut"),
        ("geonames_id_unique", "stop",
         "GeoNames id appears more than once",
         lambda df: df["geoname_id"].notna() & df["geoname_id"].duplicated(keep=False)),
    ]


def status_of(severity, failed_rows):
    """pass when nothing failed, otherwise the action taken."""
    if failed_rows == 0:
        return "pass"
    return {"quarantine": "quarantined", "warn": "warn", "stop": "fail"}[severity]


def run_row_tests(df, tests, table_name, source, id_column):
    """Run row tests on a staging table.

    Returns (clean rows, quarantined rows, test results). A row that fails
    several quarantine tests is quarantined once, with all the test names.
    """
    reasons = pd.Series("", index=df.index)
    results = []
    for name, severity, reason, test in tests:
        failed = pd.Series(test(df), index=df.index).fillna(True).astype(bool)
        failed_rows = int(failed.sum())
        results.append({"test_name": name, "table_name": table_name, "severity": severity,
                        "failed_rows": failed_rows, "status": status_of(severity, failed_rows)})
        if failed_rows and severity == "warn":
            log.warning("Test %s: %d rows (%s), kept", name, failed_rows, reason)
        if failed_rows and severity == "quarantine":
            log.info("Test %s: %d rows set aside (%s)", name, failed_rows, reason)
            reasons[failed] = reasons[failed] + name + " "

    bad = reasons != ""
    bad_rows = df.loc[bad]
    quarantined = pd.DataFrame({
        "source": [source] * len(bad_rows),
        "record_id": bad_rows[id_column].astype(str).tolist(),
        "failed_tests": reasons[bad].str.strip().str.replace(" ", ", ").tolist(),
        "record_json": [row.to_json(date_format="iso") for _, row in bad_rows.iterrows()],
    })
    clean = df.loc[~bad].reset_index(drop=True)
    return clean, quarantined, results


def run_table_tests(checks):
    """Table tests. checks is a list of (name, table, number of failures).

    All table tests have severity stop.
    """
    results = []
    for name, table_name, failures in checks:
        failures = int(failures)
        results.append({"test_name": name, "table_name": table_name, "severity": "stop",
                        "failed_rows": failures, "status": status_of("stop", failures)})
    return results


def stop_if_failed(results):
    """Raise DataTestError when a test with severity stop failed."""
    failed = [r["test_name"] for r in results if r["status"] == "fail"]
    if failed:
        raise DataTestError("Stop tests failed: " + ", ".join(failed))


def warehouse_checks(fact, dim_date, dim_place, dim_region, staged_rows, quarantined_rows):
    """Table tests on the star schema before it is loaded."""
    return [
        ("fact_event_id_unique", "fact_earthquake", fact["event_id"].duplicated().sum()),
        ("fact_not_empty", "fact_earthquake", 1 if fact.empty else 0),
        ("fact_date_key_in_dim_date", "fact_earthquake",
         (~fact["date_key"].isin(dim_date["date_key"])).sum()),
        ("fact_place_key_in_dim_place", "fact_earthquake",
         (~fact["place_key"].isin(dim_place["place_key"])).sum()),
        ("fact_region_key_in_dim_region", "fact_earthquake",
         (~fact["region_key"].isin(dim_region["region_key"])).sum()),
        ("fact_distance_not_negative", "fact_earthquake",
         (fact["distance_km"].isna() | (fact["distance_km"] < 0)).sum()),
        ("usgs_rows_add_up", "fact_earthquake",
         abs(staged_rows - quarantined_rows - len(fact))),
    ]
