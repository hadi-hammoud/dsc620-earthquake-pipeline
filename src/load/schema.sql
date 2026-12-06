/*
  Star schema of the earthquake warehouse (SQLite).

  Grain of fact_earthquake: one row per USGS earthquake event of magnitude
  4.0 or higher inside the study area (latitude 30 to 42, longitude 25 to 42),
  for the years of the study period (UTC).

  Staging tables (stg_*) are written by pandas and are not listed here.
*/

CREATE TABLE IF NOT EXISTS dim_date (
    date_key     INTEGER PRIMARY KEY,   /* YYYYMMDD, for example 20230206 */
    full_date    TEXT    NOT NULL,
    year         INTEGER NOT NULL,
    quarter      INTEGER NOT NULL,
    month        INTEGER NOT NULL,
    month_name   TEXT    NOT NULL,
    day          INTEGER NOT NULL,
    day_of_week  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_place (
    place_key     INTEGER PRIMARY KEY,  /* the GeoNames id, stable between runs */
    place_name    TEXT    NOT NULL,
    ascii_name    TEXT,
    feature_code  TEXT    NOT NULL,
    feature_label TEXT,
    governorate   TEXT,
    latitude      REAL    NOT NULL,
    longitude     REAL    NOT NULL,
    population    INTEGER,              /* NULL when GeoNames does not know it */
    elevation_m   INTEGER
);

CREATE TABLE IF NOT EXISTS dim_region (
    region_key   INTEGER PRIMARY KEY,
    region_name  TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS fact_earthquake (
    event_id          TEXT    PRIMARY KEY,  /* USGS event id */
    date_key          INTEGER NOT NULL REFERENCES dim_date (date_key),
    place_key         INTEGER NOT NULL REFERENCES dim_place (place_key),
    region_key        INTEGER NOT NULL REFERENCES dim_region (region_key),
    event_time_utc    TEXT    NOT NULL,
    magnitude         REAL    NOT NULL,
    magnitude_type    TEXT,
    magnitude_class   TEXT    NOT NULL,
    depth_km          REAL,
    depth_is_default  INTEGER NOT NULL,     /* 1 when USGS gives the default depth of 10 km */
    latitude          REAL    NOT NULL,
    longitude         REAL    NOT NULL,
    distance_km       REAL    NOT NULL,     /* to the nearest Lebanese populated place */
    distance_band     TEXT    NOT NULL,
    place_text        TEXT,                 /* USGS description of the location */
    significance      INTEGER
);

/* Rows that failed a data test, with the names of the failed tests */
CREATE TABLE IF NOT EXISTS quarantine (
    source        TEXT NOT NULL,
    record_id     TEXT,
    failed_tests  TEXT NOT NULL,
    record_json   TEXT NOT NULL
);

/* Result of every data test, for every run */
CREATE TABLE IF NOT EXISTS etl_test_results (
    run_id       TEXT    NOT NULL,
    test_name    TEXT    NOT NULL,
    table_name   TEXT    NOT NULL,
    severity     TEXT    NOT NULL,
    failed_rows  INTEGER NOT NULL,
    status       TEXT    NOT NULL
);

/* One row per pipeline run */
CREATE TABLE IF NOT EXISTS etl_run_log (
    run_id                TEXT PRIMARY KEY,
    started_at_utc        TEXT NOT NULL,
    finished_at_utc       TEXT NOT NULL,
    status                TEXT NOT NULL,
    extraction            TEXT NOT NULL,
    usgs_extracted        INTEGER,
    usgs_duplicates       INTEGER,
    usgs_quarantined      INTEGER,
    usgs_loaded           INTEGER,
    geonames_extracted    INTEGER,
    geonames_duplicates   INTEGER,
    geonames_quarantined  INTEGER,
    places_loaded         INTEGER,
    warnings              INTEGER,
    fingerprint           TEXT,
    message               TEXT
);
