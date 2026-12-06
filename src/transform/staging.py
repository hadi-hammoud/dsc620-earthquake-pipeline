"""Staging: one clean table per source.

Staging renames columns, casts types, standardizes values, turns placeholder
values into missing values and removes duplicates. It does not delete
invalid rows: the data tests in src/quality set them aside in quarantine.
"""
import csv
import json
import zipfile

import numpy as np
import pandas as pd

from src import config
from src.extract.manifest import read_manifest
from src.transform.joins import check_row_count
from src.transform.rules import standardize_region

# USGS

USGS_FIELDS = ["mag", "magType", "place", "time", "updated", "type", "status", "sig"]

USGS_STAGING_COLUMNS = [
    "event_id", "event_time_utc", "event_year", "magnitude", "magnitude_type",
    "event_type", "status", "place_text", "region", "latitude", "longitude",
    "depth_km", "depth_is_default", "significance", "updated_utc",
]


def clean_text(series):
    """Strip spaces and turn empty text into a missing value."""
    stripped = series.str.strip()
    return stripped.mask(stripped == "")


def read_usgs_raw(manifest_path=config.MANIFEST_PATH):
    """Read every USGS raw file listed in the manifest, one row per event."""
    rows = []
    for file_name in read_manifest("usgs", manifest_path)["file"]:
        with open(manifest_path.parent / file_name, encoding="utf-8") as raw_file:
            collection = json.load(raw_file)
        for feature in collection["features"]:
            properties = feature.get("properties") or {}
            coordinates = (feature.get("geometry") or {}).get("coordinates") or []
            coordinates = list(coordinates) + [None] * (3 - len(coordinates))
            row = {"id": feature.get("id")}
            for field in USGS_FIELDS:
                row[field] = properties.get(field)
            row["longitude"], row["latitude"], row["depth"] = coordinates[:3]
            rows.append(row)
    return pd.DataFrame(rows, columns=["id"] + USGS_FIELDS + ["longitude", "latitude", "depth"])


def drop_duplicate_ids(df, id_column, order_column):
    """Keep one row per id: the last one after sorting by order_column.

    Rows without an id are kept so that the data tests can quarantine them.
    """
    has_id = df[id_column].notna()
    with_id = df[has_id].sort_values([id_column, order_column])
    with_id = with_id.drop_duplicates(id_column, keep="last")
    return pd.concat([with_id, df[~has_id]])


def stage_usgs(raw):
    """Clean the USGS events. Returns the staging table."""
    df = raw.rename(columns={
        "id": "event_id", "mag": "magnitude", "magType": "magnitude_type",
        "place": "place_text", "type": "event_type", "sig": "significance",
        "depth": "depth_km",
    })

    # Text: strip spaces, empty text becomes missing, codes in lower case
    for column in ["event_id", "place_text", "magnitude_type", "event_type", "status"]:
        df[column] = clean_text(df[column].astype("object"))
    for column in ["magnitude_type", "event_type", "status"]:
        df[column] = df[column].str.lower()

    # Types: numbers, and times from milliseconds since 1970 to UTC dates
    for column in ["magnitude", "latitude", "longitude", "depth_km", "significance"]:
        df[column] = pd.to_numeric(df[column], errors="coerce")
    df["event_time_utc"] = pd.to_datetime(df["time"], unit="ms", utc=True, errors="coerce")
    df["updated_utc"] = pd.to_datetime(df["updated"], unit="ms", utc=True, errors="coerce")
    df["event_year"] = df["event_time_utc"].dt.year

    # One region name per event, and a flag for the default depth of 10 km
    df["region"] = df["place_text"].apply(standardize_region)
    df["depth_is_default"] = (df["depth_km"] == 10.0).astype(int)

    # An event can appear twice if it sits on the border of two yearly
    # windows. We keep its latest version (largest updated time).
    df = drop_duplicate_ids(df, "event_id", "updated_utc")
    df = df.sort_values(["event_time_utc", "event_id"]).reset_index(drop=True)
    return df[USGS_STAGING_COLUMNS]


# GeoNames

GEONAMES_COLUMNS = [
    "geonameid", "name", "asciiname", "alternatenames", "latitude", "longitude",
    "feature_class", "feature_code", "country_code", "cc2", "admin1", "admin2",
    "admin3", "admin4", "population", "elevation", "dem", "timezone",
    "modification_date",
]

GEONAMES_STAGING_COLUMNS = [
    "geoname_id", "place_name", "ascii_name", "latitude", "longitude",
    "feature_class", "feature_code", "country_code", "admin1_code", "governorate",
    "population", "elevation_m", "dem_m", "timezone", "modification_date",
]


def read_geonames_raw(manifest_path=config.MANIFEST_PATH):
    """Read LB.txt from the raw zip file, every column as text.

    The file has no header and no quoting. keep_default_na=False stops pandas
    from reading a place named NA as a missing value.
    """
    file_name = read_manifest("geonames", manifest_path)["file"].iloc[0]
    with zipfile.ZipFile(manifest_path.parent / file_name) as archive:
        with archive.open("LB.txt") as data:
            return pd.read_csv(data, sep="\t", header=None, names=GEONAMES_COLUMNS,
                               dtype=str, keep_default_na=False,
                               quoting=csv.QUOTE_NONE, encoding="utf-8")


def add_governorate(places):
    """Add the governorate name of each place with a left join.

    In GeoNames the rows with feature code ADM1 are the governorates, and
    every place carries the admin1 code of its governorate.
    """
    lookup = places.loc[places["feature_code"] == "ADM1", ["admin1_code", "place_name"]]
    lookup = lookup.dropna(subset=["admin1_code"]).drop_duplicates("admin1_code")
    lookup = lookup.rename(columns={"place_name": "governorate"})
    lookup["governorate"] = lookup["governorate"].str.replace("Mohafazat ", "", regex=False)

    joined = places.merge(lookup, on="admin1_code", how="left")
    check_row_count("places to governorates", len(places), len(joined))
    return joined


def stage_geonames(raw):
    """Clean the GeoNames places. Returns the staging table."""
    df = raw.rename(columns={
        "geonameid": "geoname_id", "name": "place_name", "asciiname": "ascii_name",
        "admin1": "admin1_code", "elevation": "elevation_m", "dem": "dem_m",
    })
    for column in df.columns:
        df[column] = clean_text(df[column])

    # Types
    df["geoname_id"] = pd.to_numeric(df["geoname_id"], errors="coerce").astype("Int64")
    for column in ["latitude", "longitude", "population", "elevation_m", "dem_m"]:
        df[column] = pd.to_numeric(df[column], errors="coerce")
    df["feature_class"] = df["feature_class"].str.upper()
    df["feature_code"] = df["feature_code"].str.upper()

    # Placeholder values that mean unknown become missing values
    df.loc[df["population"] == 0, "population"] = np.nan   # 0 means population unknown
    df.loc[df["dem_m"] == -9999, "dem_m"] = np.nan         # -9999 means no elevation data
    df["admin1_code"] = df["admin1_code"].replace("00", np.nan)  # 00 means no governorate
    for column in ["population", "elevation_m", "dem_m"]:
        df[column] = df[column].round().astype("Int64")

    df = add_governorate(df)
    df = drop_duplicate_ids(df, "geoname_id", "modification_date")
    df = df.sort_values("geoname_id").reset_index(drop=True)
    return df[GEONAMES_STAGING_COLUMNS]
