"""Business rules and value standardization.

Each rule is a small function so it can be tested on its own.
The same rules are listed in docs/business_rules.md.
"""

# Rule 1: what counts as a populated place in GeoNames.
# Feature class P covers cities, towns and villages. We drop the codes below
# because these places are not inhabited today or are only part of a town.
EXCLUDED_PLACE_CODES = {
    "PPLX": "section of a populated place",
    "PPLQ": "abandoned populated place",
    "PPLH": "historical populated place",
    "PPLW": "destroyed populated place",
    "PPLCH": "historical capital",
}

# Readable labels for the feature codes we keep
PLACE_CODE_LABELS = {
    "PPL": "populated place",
    "PPLA": "seat of a governorate",
    "PPLA2": "seat of a district",
    "PPLA3": "seat of a third level division",
    "PPLA4": "seat of a fourth level division",
    "PPLC": "capital",
    "PPLF": "farm village",
    "PPLG": "seat of government",
    "PPLL": "populated locality",
    "PPLR": "religious populated place",
    "PPLS": "populated places",
    "STLMT": "settlement",
}


def is_populated_place(feature_class, feature_code):
    """True for an inhabited city, town or village."""
    return feature_class == "P" and feature_code not in EXCLUDED_PLACE_CODES


# Rule 2: distance bands, lower bound included and upper bound excluded.
DISTANCE_BANDS = [
    (50, "0 to 50 km"),
    (100, "50 to 100 km"),
    (200, "100 to 200 km"),
    (500, "200 to 500 km"),
]
LAST_DISTANCE_BAND = "500 km and more"


def distance_band(distance_km):
    """Band of the distance between an earthquake and its nearest Lebanese place."""
    for upper, label in DISTANCE_BANDS:
        if distance_km < upper:
            return label
    return LAST_DISTANCE_BAND


# Rule 3: magnitude classes used by USGS
def magnitude_class(magnitude):
    """Class name of a magnitude, for example 5.3 gives Moderate (5.0 to 5.9)."""
    if magnitude < 5.0:
        return "Light (4.0 to 4.9)"
    if magnitude < 6.0:
        return "Moderate (5.0 to 5.9)"
    if magnitude < 7.0:
        return "Strong (6.0 to 6.9)"
    if magnitude < 8.0:
        return "Major (7.0 to 7.9)"
    return "Great (8.0 and more)"


# Standardization of the USGS place text into one region name.
# Most USGS place texts give a distance, a town and a country, for example
# 43 km W of Latakia, Syria. Others only name an area, such as Central Turkey,
# Cyprus region or Kahramanmaras earthquake sequence.
COUNTRIES = ["Turkey", "Greece", "Cyprus", "Syria", "Lebanon", "Israel",
             "Jordan", "Egypt", "Iraq", "Saudi Arabia", "Libya", "Bulgaria",
             "Georgia", "West Bank"]
KNOWN_REGIONS = COUNTRIES + ["Turkey-Syria border", "Eastern Mediterranean Sea",
                             "Aegean Sea", "Dead Sea"]


def standardize_region(place_text):
    """Turn the USGS place text into a country or sea name."""
    if not isinstance(place_text, str) or not place_text.strip():
        return "Other"
    # The region is the text after the last comma, or the whole text if there is no comma
    text = place_text.split(",")[-1].strip().lower()
    text = text.replace("türkiye", "turkey")

    if "kahramanmaras" in text:
        return "Turkey"
    if "turkey-syria" in text:
        return "Turkey-Syria border"
    for country in COUNTRIES:
        if country.lower() in text:
            return country
    if "mediterranean" in text:
        return "Eastern Mediterranean Sea"
    if "aegean" in text:
        return "Aegean Sea"
    if "dead sea" in text:
        return "Dead Sea"
    return "Other"
