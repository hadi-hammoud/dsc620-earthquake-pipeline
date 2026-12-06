"""The manifest lists every raw file: source, URL, time and number of records."""
import hashlib
from datetime import datetime, timezone

import pandas as pd

from src import config

COLUMNS = ["source", "url", "file", "extracted_at_utc", "records", "bytes", "sha256"]


def now_utc():
    """Current time in UTC as text, for example 2026-12-04T08:15:02+00:00."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def file_sha256(path):
    """Checksum of a file. It shows later that the raw file was never changed."""
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def make_entry(source, url, path, records, extracted_at, manifest_path=config.MANIFEST_PATH):
    """One manifest row for one raw file. The file path is stored relative to data/raw."""
    return {
        "source": source,
        "url": url,
        "file": path.relative_to(manifest_path.parent).as_posix(),
        "extracted_at_utc": extracted_at,
        "records": records,
        "bytes": path.stat().st_size,
        "sha256": file_sha256(path),
    }


def update_manifest(source, entries, manifest_path=config.MANIFEST_PATH):
    """Replace all rows of one source with the new entries.

    The old rows of this source are removed first, so running the extraction
    again never duplicates rows in the manifest.
    """
    rows = []
    if manifest_path.exists():
        old = pd.read_csv(manifest_path)
        rows = old[old["source"] != source].to_dict("records")
    rows = rows + list(entries)
    manifest = pd.DataFrame(rows, columns=COLUMNS)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest.to_csv(manifest_path, index=False)
    return manifest


def read_manifest(source, manifest_path=config.MANIFEST_PATH):
    """Manifest rows of one source. Fails clearly if the source was never extracted."""
    if not manifest_path.exists():
        raise FileNotFoundError(
            f"{manifest_path} not found. Run python run_pipeline.py once with extraction first."
        )
    manifest = pd.read_csv(manifest_path)
    rows = manifest[manifest["source"] == source]
    if rows.empty:
        raise ValueError(f"No raw files for source '{source}' in {manifest_path}")
    return rows
