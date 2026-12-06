# Earthquakes in the Eastern Mediterranean, 2020 to 2025

DSC 620 Data Engineering course project, Lebanese American University, Fall 2026.
Hady Hammoud (202208891), working alone. Topic T3.

## The question

How did the number of earthquakes of magnitude 4.0 or higher change each year from 2020 to 2025 in the Eastern Mediterranean, and which populated places in Lebanon are nearest to them?

The study area is the box between latitudes 30 and 42 and longitudes 25 and 42. It covers Lebanon, Syria, Cyprus, most of Turkey, the eastern Aegean, Israel, Jordan and northern Egypt. The results describe what happened. They do not predict earthquakes.

## Short answer

These numbers come from the run of 4 December 2026.

- The catalogue has 2,189 earthquakes: 416 in 2020, 239 in 2021, 133 in 2022, 695 in 2023, 149 in 2024 and 557 in 2025. The two peaks come from earthquake sequences: 486 events in the area of the Kahramanmaras sequence in Turkey between 6 February and 31 March 2023, and 351 events in the swarm near Santorini and Amorgos in Greece in February 2025.
- 98 earthquakes were within 200 km of a Lebanese populated place, and 72 of them were in 2023. For these 98, the nearest place is most often Nasriyé in Aakkâr (54 times). The closest event was a magnitude 4.1 on 8 February 2023, 5 km from Mrâh el Mahlisé in Baalbek-Hermel.
- Over the whole area, the nearest Lebanese place depends on where the earthquake is. For Turkey it is most often Nasriyé on the northern border (716 of 1,068 events). For Greece it is a place on the coast: Hamra in Beirut (452 of 1,034), En Nâqoûra at the southern border (306) or Tyre (165). For Cyprus it is mostly Hamra (29 of 39).

![Dashboard](docs/dashboard.png)

## Sources

| Source | Type | Access | Key | Updates | Terms |
|---|---|---|---|---|---|
| [USGS earthquake catalogue](https://earthquake.usgs.gov/fdsnws/event/1/) | API, GeoJSON | `requests`, one call per year and page | none | new and revised events every few minutes | US Government public domain, credit USGS |
| [GeoNames Lebanon, LB.zip](https://download.geonames.org/export/dump/LB.zip) | file, zipped tab separated text | one download per run | none | daily | Creative Commons Attribution 4.0, credit GeoNames |

## How to run from a fresh clone

You need Python 3.11 or newer and an internet connection.

```bash
git clone https://github.com/hadi-hammoud/dsc620-earthquake-pipeline.git
cd dsc620-earthquake-pipeline
python -m venv .venv
source .venv/bin/activate          # on Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # on Windows: copy .env.example .env
python run_pipeline.py             # about 20 seconds
python dashboard/app.py            # then open http://127.0.0.1:8050
```

Put your own contact email in the `USER_AGENT` line of `.env`. No API key is needed.

The map of the dashboard downloads the country outlines from cdn.plot.ly when the page opens, so it needs an internet connection. The other charts and the table work offline.

Other commands:

```bash
python run_pipeline.py --skip-extract   # rebuild everything from the raw files already saved
pytest                                  # unit tests
```

## What one run does

1. Extract. For each year, the USGS API is asked how many events match, then the events are downloaded in pages of 500 with `limit` and `offset`. GeoNames `LB.zip` is downloaded once. Every answer is saved untouched in `data/raw/` and listed in `data/raw/manifest.csv` with its URL, time, number of records and checksum. Network errors and the answers 429, 500, 502, 503 and 504 get up to four tries, with a growing wait, and the pipeline waits one second between requests.
2. Stage. One staging table per source (`stg_usgs_earthquakes`, `stg_geonames_places`): columns renamed, types cast, values standardized, placeholder values turned into NULL, duplicates removed.
3. Test. 24 data tests run on every run. Rows that fail a test with severity quarantine go to the `quarantine` table with the test names. Warnings are logged. A failed stop test ends the run before anything is loaded.
4. Transform. Business rules (see [docs/business_rules.md](docs/business_rules.md)) and the join of every earthquake to its nearest Lebanese populated place, with row counts checked before and after each join.
5. Load. The star schema is loaded into SQLite (`data/warehouse/earthquakes.db`) as a full refresh inside one transaction.

Every run writes to `logs/pipeline.log` and adds a row to the `etl_run_log` table with the row counts and a fingerprint of the tables. A second run on the same data gives the same fingerprint, and the log says so.

## Data model

![Star schema](docs/star_schema.png)

Grain of `fact_earthquake`: one row per USGS earthquake event of magnitude 4.0 or higher inside the study area, for 2020 to 2025 (UTC dates).

## Project layout

```text
run_pipeline.py          one command: extract, stage, test, transform, load
src/config.py            settings, read from .env
src/extract/             usgs.py, geonames.py, http_utils.py (retries), manifest.py
src/transform/           staging.py, rules.py (business rules), geo.py (distances), joins.py
src/quality/checks.py    data tests and quarantine
src/load/                schema.sql, warehouse.py (star schema, load), run_log.py
dashboard/app.py         the Dash application
tests/                   unit tests (pytest)
docs/                    diagrams, screenshots, business rules, report and slides
.github/workflows/ci.yml unit tests and a small end to end run on every push
```

## Credits

Earthquake data: U.S. Geological Survey, Earthquake Hazards Program. Place data: GeoNames (geonames.org), Creative Commons Attribution 4.0.
