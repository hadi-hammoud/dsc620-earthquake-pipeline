"""Distance on the Earth and nearest place search."""
import numpy as np

EARTH_RADIUS_KM = 6371.0088  # mean Earth radius


def haversine_km(lat1, lon1, lat2, lon2):
    """Great circle distance in km between points given in degrees.

    Works on single numbers and on numpy arrays.
    """
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2)
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(a))


def nearest_place(event_lats, event_lons, place_lats, place_lons, chunk_size=500):
    """For each event, return the index of the closest place and the distance in km.

    We compute the distance from each event to every place and keep the
    smallest one. Events are handled in chunks to keep memory use small.
    When two places are at the same distance, argmin keeps the first one, so
    the places must be sorted the same way on every run.
    """
    event_lats = np.asarray(event_lats, dtype=float)
    event_lons = np.asarray(event_lons, dtype=float)
    place_lats = np.asarray(place_lats, dtype=float)
    place_lons = np.asarray(place_lons, dtype=float)

    indexes = []
    distances = []
    for start in range(0, len(event_lats), chunk_size):
        lats = event_lats[start:start + chunk_size, None]
        lons = event_lons[start:start + chunk_size, None]
        matrix = haversine_km(lats, lons, place_lats[None, :], place_lons[None, :])
        indexes.append(matrix.argmin(axis=1))
        distances.append(matrix.min(axis=1))

    if not indexes:
        return np.array([], dtype=int), np.array([], dtype=float)
    return np.concatenate(indexes), np.concatenate(distances)
