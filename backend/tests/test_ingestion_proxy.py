"""Ingestion Open-Meteo proxy routing tests (offline, mocked HTTP)."""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app.ingestion as ingestion

ARCHIVE_PARAMS = {
    "latitude": "23.81",
    "longitude": "90.41",
    "start_date": "2026-12-19",
    "end_date": "2026-12-21",
    "daily": "temperature_2m_mean",
    "timezone": "Asia/Dhaka",
}


def test_default_routes_via_proxy_with_mode_and_no_timezone(monkeypatch):
    monkeypatch.delenv("OPEN_METEO_PROXY_URL", raising=False)
    for mode, direct in [
        ("archive", ingestion.ARCHIVE_URL),
        ("forecast", ingestion.FORECAST_URL),
        ("air", ingestion.AIR_QUALITY_URL),
    ]:
        url, params = ingestion._open_meteo_endpoint(mode, direct, dict(ARCHIVE_PARAMS))
        assert url == ingestion.DEFAULT_OPEN_METEO_PROXY_URL
        assert params["mode"] == mode
        assert "timezone" not in params  # proxy fixes Asia/Dhaka server-side
        assert params["latitude"] == "23.81"


def test_empty_env_means_direct(monkeypatch):
    monkeypatch.setenv("OPEN_METEO_PROXY_URL", "")
    url, params = ingestion._open_meteo_endpoint(
        "archive", ingestion.ARCHIVE_URL, dict(ARCHIVE_PARAMS)
    )
    assert url == ingestion.ARCHIVE_URL
    assert params == ARCHIVE_PARAMS  # unchanged, timezone kept


def test_custom_proxy_override(monkeypatch):
    monkeypatch.setenv("OPEN_METEO_PROXY_URL", "https://example.test/proxy")
    url, params = ingestion._open_meteo_endpoint(
        "air", ingestion.AIR_QUALITY_URL, dict(ARCHIVE_PARAMS)
    )
    assert url == "https://example.test/proxy"
    assert params["mode"] == "air"


def _resp(status, payload=None, text=""):
    r = MagicMock()
    r.status_code = status
    r.headers = {}
    r.text = text
    r.json.return_value = payload if payload is not None else {}
    if status >= 400:
        r.raise_for_status.side_effect = requests.HTTPError(f"HTTP {status}")
    return r


def test_request_sends_user_agent_and_returns_json():
    with patch.object(ingestion.requests, "get", return_value=_resp(200, {"ok": 1})) as get:
        out = ingestion._request_with_retry("https://x.test", {"mode": "archive"}, mode="archive")
    assert out == {"ok": 1}
    assert get.call_args.kwargs["headers"]["User-Agent"] == ingestion.USER_AGENT


def test_persistent_429_raises_instead_of_returning_none():
    with patch.object(
        ingestion.requests, "get",
        return_value=_resp(429, text='{"reason":"Daily API request limit exceeded"}'),
    ), patch.object(ingestion.time, "sleep"):
        with pytest.raises(requests.HTTPError, match="429"):
            ingestion._request_with_retry("https://x.test", {}, mode="forecast")


def test_429_then_success_retries():
    with patch.object(
        ingestion.requests, "get",
        side_effect=[_resp(429, text="quota"), _resp(200, {"ok": 2})],
    ), patch.object(ingestion.time, "sleep"):
        out = ingestion._request_with_retry("https://x.test", {}, mode="air")
    assert out == {"ok": 2}
