"""Extract earthquakes from the USGS earthquake catalogue API (GeoJSON).

API documentation: https://earthquake.usgs.gov/fdsnws/event/1/
No key is needed. We ask for one calendar year at a time, first count the
events of that year, then download them page by page with limit and offset.
"""
import logging
import math
import shutil

from src import config
from src.extract.http_utils import get_with_retry, make_session
from src.extract.manifest import make_entry, now_utc, update_manifest

log = logging.getLogger(__name__)

SOURCE = "usgs"


def year_params(year):
    """Filters for one calendar year of the study area.

    The end time is 1 January of the next year. With 31 December as end time
    the API stops at 00:00 on that day and the last day of the year is lost.
    """
    return {
        "format": "geojson",
        "starttime": f"{year}-01-01",
        "endtime": f"{year + 1}-01-01",
        "minmagnitude": config.MIN_MAGNITUDE,
        "minlatitude": config.MIN_LATITUDE,
        "maxlatitude": config.MAX_LATITUDE,
        "minlongitude": config.MIN_LONGITUDE,
        "maxlongitude": config.MAX_LONGITUDE,
        "orderby": "time-asc",
    }


def count_events(session, year):
    """Ask the API how many events match the filters for one year."""
    response = get_with_retry(session, f"{config.USGS_BASE_URL}/count", year_params(year))
    return int(response.json()["count"])


def extract_usgs(start_year=config.START_YEAR, end_year=config.END_YEAR,
                 raw_dir=config.RAW_DIR / "usgs", manifest_path=config.MANIFEST_PATH,
                 page_size=config.USGS_PAGE_SIZE, session=None):
    """Download every page of every year and save each answer untouched.

    Files go first to a temporary folder. Only when every page is saved do
    they replace the files of the previous run, so a failed run never leaves
    half of the raw data. Returns the number of events downloaded.
    """
    session = session or make_session()
    tmp_dir = raw_dir.with_name(raw_dir.name + "_tmp")
    shutil.rmtree(tmp_dir, ignore_errors=True)
    tmp_dir.mkdir(parents=True)

    downloads = []  # (url, file name, records, time) for the manifest
    total = 0
    for year in range(start_year, end_year + 1):
        expected = count_events(session, year)
        pages = math.ceil(expected / page_size)
        year_total = 0
        for page in range(1, pages + 1):
            params = year_params(year)
            params["limit"] = page_size
            params["offset"] = (page - 1) * page_size + 1  # USGS offsets start at 1
            response = get_with_retry(session, f"{config.USGS_BASE_URL}/query", params)

            file_name = f"usgs_{year}_page{page:02d}.geojson"
            (tmp_dir / file_name).write_bytes(response.content)  # bytes exactly as received
            records = len(response.json()["features"])
            downloads.append((response.url, file_name, records, now_utc()))
            year_total += records

        if year_total != expected:
            log.warning("USGS %d: the API counted %d events but the pages gave %d",
                        year, expected, year_total)
        log.info("USGS %d: %d events in %d page(s)", year, year_total, pages)
        total += year_total

    # Every page is saved: replace the previous raw files with the new ones
    shutil.rmtree(raw_dir, ignore_errors=True)
    tmp_dir.rename(raw_dir)

    entries = [make_entry(SOURCE, url, raw_dir / name, records, when, manifest_path)
               for url, name, records, when in downloads]
    update_manifest(SOURCE, entries, manifest_path)
    log.info("USGS: %d events saved in %d raw files", total, len(entries))
    return total
