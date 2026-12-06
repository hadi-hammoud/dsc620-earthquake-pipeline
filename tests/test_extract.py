"""Unit tests for extraction. A fake session replaces the network."""
import json

import pandas as pd
import pytest
import requests

from src.extract import http_utils
from src.extract.manifest import update_manifest
from src.extract.usgs import extract_usgs


class FakeResponse:
    def __init__(self, status_code=200, body=None, url="https://example.org", headers=None):
        self.status_code = status_code
        self.content = json.dumps(body or {}).encode()
        self.url = url
        self.headers = headers or {}

    def json(self):
        return json.loads(self.content)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


class ListSession:
    """Gives back the prepared responses one after the other."""
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def get(self, url, params=None, timeout=None):
        self.calls += 1
        return self.responses.pop(0)


class FakeUsgsSession:
    """Answers like the USGS API for a catalogue of `total` events per year."""
    def __init__(self, total):
        self.total = total
        self.offsets = []

    def get(self, url, params=None, timeout=None):
        if url.endswith("/count"):
            return FakeResponse(body={"count": self.total})
        self.offsets.append(params["offset"])
        start = params["offset"] - 1
        ids = range(start, min(start + params["limit"], self.total))
        features = [{"id": f"ev{params['starttime'][:4]}_{i}"} for i in ids]
        return FakeResponse(body={"features": features}, url=url)


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """Tests must not sleep between retries."""
    monkeypatch.setattr(http_utils.time, "sleep", lambda seconds: None)


def test_retry_on_server_error_then_success():
    session = ListSession([FakeResponse(503), FakeResponse(429), FakeResponse(200, {"ok": 1})])
    response = http_utils.get_with_retry(session, "https://example.org", pause=0)
    assert response.json() == {"ok": 1}
    assert session.calls == 3


def test_no_retry_on_bad_request():
    session = ListSession([FakeResponse(400), FakeResponse(200)])
    with pytest.raises(requests.HTTPError):
        http_utils.get_with_retry(session, "https://example.org", pause=0)
    assert session.calls == 1


def test_gives_up_after_max_retries():
    session = ListSession([FakeResponse(503)] * 3)
    with pytest.raises(requests.HTTPError):
        http_utils.get_with_retry(session, "https://example.org", max_retries=3, pause=0)
    assert session.calls == 3


def test_usgs_pagination_and_rerun_replaces_files(tmp_path):
    raw_dir = tmp_path / "raw" / "usgs"
    manifest = tmp_path / "raw" / "manifest.csv"
    session = FakeUsgsSession(total=5)

    total = extract_usgs(2024, 2024, raw_dir, manifest, page_size=2, session=session)
    assert total == 5
    assert session.offsets == [1, 3, 5]  # three pages of at most two events
    assert len(list(raw_dir.glob("*.geojson"))) == 3

    # A second run with fewer pages must replace the files and the manifest rows
    extract_usgs(2024, 2024, raw_dir, manifest, page_size=5, session=FakeUsgsSession(total=5))
    assert len(list(raw_dir.glob("*.geojson"))) == 1
    rows = pd.read_csv(manifest)
    assert len(rows) == 1 and rows["records"].sum() == 5


def test_manifest_update_never_duplicates_rows(tmp_path):
    manifest = tmp_path / "manifest.csv"
    entry = {"source": "geonames", "url": "u", "file": "f", "extracted_at_utc": "t",
             "records": 10, "bytes": 1, "sha256": "x"}
    other = dict(entry, source="usgs")
    update_manifest("usgs", [other], manifest)
    update_manifest("geonames", [entry], manifest)
    update_manifest("geonames", [entry], manifest)
    rows = pd.read_csv(manifest)
    assert sorted(rows["source"]) == ["geonames", "usgs"]
