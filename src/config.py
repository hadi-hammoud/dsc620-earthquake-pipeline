"""Settings used by every part of the pipeline.

Values that may change between machines are read from the .env file.
The defaults below are the ones used for the project.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_DIR / ".env")

# Folders and files
DATA_DIR = PROJECT_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
MANIFEST_PATH = RAW_DIR / "manifest.csv"
WAREHOUSE_PATH = DATA_DIR / "warehouse" / "earthquakes.db"
LOG_DIR = PROJECT_DIR / "logs"

# Study period in whole calendar years (UTC)
START_YEAR = int(os.getenv("START_YEAR", "2020"))
END_YEAR = int(os.getenv("END_YEAR", "2025"))

# Study area: the Eastern Mediterranean box used in the proposal
MIN_MAGNITUDE = 4.0
MIN_LATITUDE = 30.0
MAX_LATITUDE = 42.0
MIN_LONGITUDE = 25.0
MAX_LONGITUDE = 42.0

# A box around Lebanon with a small margin, used to test GeoNames coordinates
LEBANON_MIN_LAT = 33.0
LEBANON_MAX_LAT = 34.8
LEBANON_MIN_LON = 35.0
LEBANON_MAX_LON = 36.7

# Sources
USGS_BASE_URL = "https://earthquake.usgs.gov/fdsnws/event/1"
GEONAMES_URL = "https://download.geonames.org/export/dump/LB.zip"

# Politeness and error handling for HTTP requests
USER_AGENT = os.getenv(
    "USER_AGENT", "DSC620-earthquake-pipeline/1.0 (LAU student course project)"
)
REQUEST_PAUSE_SECONDS = float(os.getenv("REQUEST_PAUSE_SECONDS", "1"))
REQUEST_TIMEOUT_SECONDS = 60
MAX_RETRIES = 4  # tries in all for one request, so at most 3 waits: 1, 2 and 4 s
USGS_PAGE_SIZE = int(os.getenv("USGS_PAGE_SIZE", "500"))
