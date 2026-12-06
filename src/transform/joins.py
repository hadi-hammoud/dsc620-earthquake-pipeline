"""Joins between the two sources. Every join is checked by counting rows."""
import logging

from src.transform.geo import nearest_place
from src.transform.rules import distance_band, is_populated_place, magnitude_class

log = logging.getLogger(__name__)


class RowCountError(Exception):
    """A join added or lost rows."""


def check_row_count(step, rows_before, rows_after):
    """Stop the run if a join changed the number of rows.

    All our joins are many to one (each earthquake has one place, each place
    has one governorate), so the row count must stay the same.
    """
    log.info("Join check, %s: %d rows before, %d rows after", step, rows_before, rows_after)
    if rows_before != rows_after:
        raise RowCountError(f"{step}: {rows_before} rows before the join, {rows_after} after")


def select_populated_places(places):
    """Business rule 1: keep only inhabited places (see rules.is_populated_place).

    The result is sorted by GeoNames id. The nearest place search keeps the
    first place when two places are at the same distance, so this sort makes
    the answer the same on every run.
    """
    keep = [is_populated_place(feature_class, feature_code)
            for feature_class, feature_code in zip(places["feature_class"], places["feature_code"])]
    return places[keep].sort_values("geoname_id").reset_index(drop=True)


def attach_nearest_place(quakes, places):
    """Join every earthquake to its nearest Lebanese populated place.

    Step 1 finds the key of the nearest place and the distance in km.
    Step 2 is a left join on that key to bring the place name and governorate.
    Then business rules 2 and 3 add the distance band and the magnitude class.
    """
    index, distance = nearest_place(quakes["latitude"], quakes["longitude"],
                                    places["latitude"], places["longitude"])
    quakes = quakes.copy()
    quakes["place_key"] = places["geoname_id"].astype("int64").to_numpy()[index]
    quakes["distance_km"] = distance.round(2)

    place_columns = places[["geoname_id", "place_name", "governorate"]].rename(
        columns={"geoname_id": "place_key"})
    joined = quakes.merge(place_columns, on="place_key", how="left")
    check_row_count("earthquakes to nearest place", len(quakes), len(joined))

    joined["distance_band"] = joined["distance_km"].apply(distance_band)
    joined["magnitude_class"] = joined["magnitude"].apply(magnitude_class)
    return joined
