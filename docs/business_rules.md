# Business rules and data tests

The code of each rule is in `src/transform/rules.py` and the tests are in `src/quality/checks.py`.

## Business rules

1. Populated place. A GeoNames row is a populated place when its feature class is P and its feature code is not PPLX (section of a town), PPLQ (abandoned), PPLH (historical), PPLW (destroyed) or PPLCH (historical capital). In LB.zip this keeps 3,310 of the 3,723 class P rows.
2. Nearest place. For each earthquake we compute the great circle (haversine) distance to every populated place, with an Earth radius of 6,371.0088 km, and keep the smallest. Places are sorted by GeoNames id, so when two places are at the same distance the one with the smallest id wins and the answer is the same on every run.
3. Distance band. 0 to 50 km, 50 to 100 km, 100 to 200 km, 200 to 500 km, 500 km and more. The lower bound is in the band and the upper bound is not.
4. Magnitude class. USGS classes: light 4.0 to 4.9, moderate 5.0 to 5.9, strong 6.0 to 6.9, major 7.0 to 7.9, great 8.0 and more.
5. Year. The year of an earthquake is its year in UTC, the time zone of the catalogue.

## Standardization in staging

- The USGS place text becomes one region name: the text after the last comma, matched to a country or sea. `Central Turkey` and both spellings of `Kahramanmaras earthquake sequence` become Turkey, and `Cyprus region` becomes Cyprus.
- Magnitude type, event type and status are stripped and put in lower case.
- In GeoNames, a population of 0 means unknown and becomes NULL, an elevation model value of -9999 means no data and becomes NULL, and the admin1 code 00 means no governorate and becomes NULL.
- The governorate name comes from the ADM1 rows of the same file, with the prefix `Mohafazat` removed.
- A depth of exactly 10 km is a default value that USGS uses when the depth is not known well. The value is kept and flagged in `depth_is_default`.

## Data tests

| Test | Table | Severity |
|---|---|---|
| usgs_raw_rows_match_manifest | raw usgs | stop |
| geonames_raw_rows_match_manifest | raw geonames | stop |
| usgs_required_fields_not_null | stg_usgs_earthquakes | quarantine |
| usgs_event_type_is_earthquake | stg_usgs_earthquakes | quarantine |
| usgs_magnitude_in_range (4.0 to 10.0) | stg_usgs_earthquakes | quarantine |
| usgs_inside_study_area | stg_usgs_earthquakes | quarantine |
| usgs_depth_in_range (-10 to 700 km) | stg_usgs_earthquakes | quarantine |
| usgs_year_in_study_period | stg_usgs_earthquakes | quarantine |
| usgs_magnitude_type_accepted | stg_usgs_earthquakes | warn |
| usgs_region_recognized | stg_usgs_earthquakes | warn |
| usgs_place_text_complete | stg_usgs_earthquakes | warn |
| usgs_event_id_unique | stg_usgs_earthquakes | stop |
| geonames_required_fields_not_null | stg_geonames_places | quarantine |
| geonames_inside_lebanon | stg_geonames_places | quarantine |
| geonames_feature_class_accepted | stg_geonames_places | quarantine |
| geonames_timezone_is_beirut | stg_geonames_places | warn |
| geonames_id_unique | stg_geonames_places | stop |
| fact_event_id_unique | fact_earthquake | stop |
| fact_not_empty | fact_earthquake | stop |
| fact_date_key_in_dim_date (relationship) | fact_earthquake | stop |
| fact_place_key_in_dim_place (relationship) | fact_earthquake | stop |
| fact_region_key_in_dim_region (relationship) | fact_earthquake | stop |
| fact_distance_not_negative | fact_earthquake | stop |
| usgs_rows_add_up (staged = loaded + quarantined) | fact_earthquake | stop |
