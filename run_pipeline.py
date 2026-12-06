"""Run the whole pipeline with one command: extract, stage, test, transform, load.

    python run_pipeline.py                 full run, downloads the data again
    python run_pipeline.py --skip-extract  same steps, reuses the raw files in data/raw

Every run writes to logs/pipeline.log and adds one row to the etl_run_log table.
"""
import argparse
import logging
import sys
import time
from datetime import datetime, timezone

import pandas as pd

from src import config
from src.extract.geonames import extract_geonames
from src.extract.manifest import read_manifest
from src.extract.usgs import extract_usgs
from src.load import run_log
from src.load.warehouse import (build_dim_date, build_dim_place, build_dim_region,
                                build_fact, count_rows, fingerprint, load_warehouse,
                                save_staging)
from src.quality.checks import (geonames_row_tests, run_row_tests, run_table_tests,
                                stop_if_failed, usgs_row_tests, warehouse_checks)
from src.transform.joins import attach_nearest_place, select_populated_places
from src.transform.staging import (read_geonames_raw, read_usgs_raw, stage_geonames,
                                   stage_usgs)

log = logging.getLogger("pipeline")


def setup_logging():
    """Write the log to the screen and to logs/pipeline.log, with UTC times."""
    config.LOG_DIR.mkdir(exist_ok=True)
    logging.Formatter.converter = time.gmtime
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)sZ %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
        handlers=[logging.FileHandler(config.LOG_DIR / "pipeline.log", encoding="utf-8"),
                  logging.StreamHandler(sys.stdout)],
    )


def utc_now():
    return datetime.now(timezone.utc)


def run_steps(skip_extract, run, results):
    """All the steps of one run. Counts are written into run, test results into results."""
    # Step 1: extract
    if skip_extract:
        log.info("Step 1: extraction skipped, reusing the raw files in %s", config.RAW_DIR)
    else:
        log.info("Step 1: extract")
        extract_usgs()
        extract_geonames()

    # Step 2: one staging table per source
    log.info("Step 2: staging")
    usgs_raw = read_usgs_raw()
    places_raw = read_geonames_raw()
    run["usgs_extracted"] = len(usgs_raw)
    run["geonames_extracted"] = len(places_raw)
    results.extend(run_table_tests([
        ("usgs_raw_rows_match_manifest", "raw usgs",
         abs(read_manifest("usgs")["records"].sum() - len(usgs_raw))),
        ("geonames_raw_rows_match_manifest", "raw geonames",
         abs(read_manifest("geonames")["records"].sum() - len(places_raw))),
    ]))
    stop_if_failed(results)

    usgs = stage_usgs(usgs_raw)
    places = stage_geonames(places_raw)
    run["usgs_duplicates"] = len(usgs_raw) - len(usgs)
    run["geonames_duplicates"] = len(places_raw) - len(places)
    save_staging({"stg_usgs_earthquakes": usgs, "stg_geonames_places": places})
    log.info("Staging: %d earthquakes (%d duplicates removed), %d places (%d duplicates removed)",
             len(usgs), run["usgs_duplicates"], len(places), run["geonames_duplicates"])

    # Step 3: data tests on the staging tables, failing rows go to quarantine
    log.info("Step 3: data tests on staging")
    usgs_clean, usgs_bad, usgs_results = run_row_tests(
        usgs, usgs_row_tests(config.START_YEAR, config.END_YEAR),
        "stg_usgs_earthquakes", "usgs", "event_id")
    places_clean, places_bad, places_results = run_row_tests(
        places, geonames_row_tests(), "stg_geonames_places", "geonames", "geoname_id")
    results.extend(usgs_results + places_results)
    run["usgs_quarantined"] = len(usgs_bad)
    run["geonames_quarantined"] = len(places_bad)
    stop_if_failed(results)

    # Step 4: business rules and joins
    log.info("Step 4: business rules and joins")
    populated = select_populated_places(places_clean)
    log.info("Business rule 1: %d of %d valid places are populated places",
             len(populated), len(places_clean))
    quakes = attach_nearest_place(usgs_clean, populated)

    # Step 5: build the star schema and test it before loading
    log.info("Step 5: build and test the star schema")
    dim_date = build_dim_date(config.START_YEAR, config.END_YEAR)
    dim_place = build_dim_place(populated)
    dim_region = build_dim_region(quakes)
    fact = build_fact(quakes, dim_region)
    results.extend(run_table_tests(warehouse_checks(
        fact, dim_date, dim_place, dim_region, len(usgs), len(usgs_bad))))
    stop_if_failed(results)

    # Step 6: load everything in one transaction
    log.info("Step 6: load the warehouse")
    quarantine = pd.DataFrame(usgs_bad.to_dict("records") + places_bad.to_dict("records"),
                              columns=usgs_bad.columns)
    load_warehouse({"dim_date": dim_date, "dim_place": dim_place, "dim_region": dim_region,
                    "fact_earthquake": fact, "quarantine": quarantine})
    run["usgs_loaded"] = count_rows("fact_earthquake")
    run["places_loaded"] = count_rows("dim_place")


def log_summary(run, results):
    """Row counts that add up, and the data test totals."""
    if run.get("usgs_loaded") is not None:
        log.info("USGS: %d extracted, %d duplicates removed, %d quarantined, %d loaded into fact_earthquake",
                 run["usgs_extracted"], run["usgs_duplicates"], run["usgs_quarantined"],
                 run["usgs_loaded"])
        not_populated = (run["geonames_extracted"] - run["geonames_duplicates"]
                         - run["geonames_quarantined"] - run["places_loaded"])
        log.info("GeoNames: %d extracted, %d duplicates removed, %d quarantined, "
                 "%d not populated places (business rule 1), %d loaded into dim_place",
                 run["geonames_extracted"], run["geonames_duplicates"],
                 run["geonames_quarantined"], not_populated, run["places_loaded"])
    statuses = [r["status"] for r in results]
    log.info("Data tests: %d run, %d passed, %d set rows aside, %d warned, %d failed",
             len(statuses), statuses.count("pass"), statuses.count("quarantined"),
             statuses.count("warn"), statuses.count("fail"))
    log.info("Run %s finished with status %s (%s)", run["run_id"], run["status"], run["message"])


def main():
    parser = argparse.ArgumentParser(description="Earthquake pipeline: extract, stage, test, load.")
    parser.add_argument("--skip-extract", action="store_true",
                        help="reuse the raw files already saved in data/raw")
    args = parser.parse_args()
    setup_logging()

    started = utc_now()
    run = {
        "run_id": started.strftime("%Y%m%dT%H%M%SZ"),
        "started_at_utc": started.isoformat(timespec="seconds"),
        "extraction": "skipped" if args.skip_extract else "done",
    }
    results = []
    log.info("Run %s started, study period %d to %d",
             run["run_id"], config.START_YEAR, config.END_YEAR)
    previous = run_log.last_success_fingerprint()

    try:
        run_steps(args.skip_extract, run, results)
        run["fingerprint"] = fingerprint()
        run["status"] = "success"
        if previous is None:
            run["message"] = "first successful run"
        elif run["fingerprint"] == previous:
            run["message"] = "same tables as the previous successful run"
        else:
            run["message"] = "tables changed since the previous successful run"
    except Exception as error:
        log.exception("Run failed")
        run["status"] = "failed"
        run["message"] = f"{type(error).__name__}: {error}"

    run["warnings"] = sum(1 for r in results if r["status"] == "warn")
    run["finished_at_utc"] = utc_now().isoformat(timespec="seconds")
    run_log.save_test_results(run["run_id"], results)
    run_log.save_run(run)
    log_summary(run, results)
    return 0 if run["status"] == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
