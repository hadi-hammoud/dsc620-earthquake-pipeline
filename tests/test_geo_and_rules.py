"""Unit tests for the distance functions and the business rules."""
import numpy as np
import pytest

from src.transform.geo import haversine_km, nearest_place
from src.transform.rules import (distance_band, is_populated_place, magnitude_class,
                                 standardize_region)


def test_haversine_same_point_is_zero():
    assert haversine_km(33.89, 35.50, 33.89, 35.50) == pytest.approx(0.0)


def test_haversine_beirut_to_tripoli():
    # Beirut (33.8938, 35.5018) to Tripoli (34.4367, 35.8497) is about 68 km
    distance = haversine_km(33.8938, 35.5018, 34.4367, 35.8497)
    assert distance == pytest.approx(68.3, abs=0.5)


def test_haversine_one_degree_of_latitude():
    # One degree along a meridian is 2 * pi * R / 360, about 111.2 km
    assert haversine_km(0, 0, 1, 0) == pytest.approx(111.195, abs=0.01)


def test_nearest_place_finds_the_closest_one():
    place_lats = np.array([33.0, 34.0, 35.0])
    place_lons = np.array([35.0, 35.0, 35.0])
    index, distance = nearest_place([34.1, 33.1], [35.0, 35.0], place_lats, place_lons)
    assert list(index) == [1, 0]
    assert distance[0] == pytest.approx(11.12, abs=0.05)


def test_nearest_place_tie_goes_to_the_first_place():
    # In GeoNames some places share the same coordinates (for example three
    # places at 33.76667, 35.55). The first place in the list must win.
    index, _ = nearest_place([34.0], [35.0], [33.76667, 33.76667], [35.55, 35.55])
    assert list(index) == [0]


@pytest.mark.parametrize("place_text, expected", [
    ("43 km W of Latakia, Syria", "Syria"),
    ("5 km SE of Kéfalos, Greece", "Greece"),
    ("Central Turkey", "Turkey"),
    ("Kahramanmaras Earthquake Sequence", "Turkey"),
    ("Kahramanmaras earthquake sequence", "Turkey"),
    ("Turkey-Syria border region", "Turkey-Syria border"),
    ("Cyprus region", "Cyprus"),
    ("eastern Mediterranean Sea", "Eastern Mediterranean Sea"),
    ("Dead Sea region", "Dead Sea"),
    ("", "Other"),
    (None, "Other"),
])
def test_standardize_region(place_text, expected):
    assert standardize_region(place_text) == expected


@pytest.mark.parametrize("km, expected", [
    (0, "0 to 50 km"),
    (49.99, "0 to 50 km"),
    (50, "50 to 100 km"),
    (199.9, "100 to 200 km"),
    (200, "200 to 500 km"),
    (500, "500 km and more"),
])
def test_distance_band_edges(km, expected):
    assert distance_band(km) == expected


def test_magnitude_class():
    assert magnitude_class(4.0) == "Light (4.0 to 4.9)"
    assert magnitude_class(5.3) == "Moderate (5.0 to 5.9)"
    assert magnitude_class(7.8) == "Major (7.0 to 7.9)"


def test_populated_place_rule():
    assert is_populated_place("P", "PPL")
    assert is_populated_place("P", "PPLC")
    assert not is_populated_place("P", "PPLX")   # section of a town
    assert not is_populated_place("P", "PPLQ")   # abandoned
    assert not is_populated_place("H", "STM")    # a stream
