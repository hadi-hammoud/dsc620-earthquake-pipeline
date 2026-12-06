"""Extract the GeoNames file for Lebanon (LB.zip).

The file is a zipped, tab separated text file in UTF-8 with one row per
geographic feature. It is free under a Creative Commons Attribution licence.
We download this one file per run and never crawl the site.
"""
import logging
import zipfile

from src import config
from src.extract.http_utils import get_with_retry, make_session
from src.extract.manifest import make_entry, now_utc, update_manifest

log = logging.getLogger(__name__)

SOURCE = "geonames"
DATA_FILE = "LB.txt"  # the data file inside the zip


def count_records(zip_path):
    """Number of non empty lines in LB.txt, one line is one place."""
    with zipfile.ZipFile(zip_path) as archive:
        with archive.open(DATA_FILE) as data:
            return sum(1 for line in data if line.strip())


def extract_geonames(raw_dir=config.RAW_DIR / "geonames",
                     manifest_path=config.MANIFEST_PATH, session=None):
    """Download LB.zip, save it untouched and add it to the manifest."""
    session = session or make_session()
    response = get_with_retry(session, config.GEONAMES_URL)

    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / "LB.zip"
    tmp_path = raw_dir / "LB.zip.part"
    tmp_path.write_bytes(response.content)  # bytes exactly as received
    tmp_path.replace(path)  # the old file is replaced only after a full download

    records = count_records(path)
    entry = make_entry(SOURCE, response.url, path, records, now_utc(), manifest_path)
    update_manifest(SOURCE, [entry], manifest_path)
    log.info("GeoNames: %d places saved in %s", records, path.name)
    return records
