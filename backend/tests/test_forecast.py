"""Phase 3 forecast outlook tests (offline, mocked Open-Meteo)."""

import sys
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app.forecast as forecast
from app.forecast import ForecastUnavailable, compute_outlook, get_forecast_weather
from app.risk_engine import calculate_environmental_score, factor_contributions

TODAY = date(2026, 12, 26)


def _forecast_days(rain=10.0, temp=28.0, rh=86.0):
    return [
        {
            "date": (TODAY + timedelta(days=h)).isoformat(),
            "temp_mean": temp,
            "humidity_mean": rh,
            "rainfall_mm": rain,
        }
        for h in range(1, 15)
    ]


def _observed(days=29, rain=10.0):
    return {
        (TODAY - timedelta(days=i)).isoformat(): rain for i in range(days)
    }


def test_window_roll_math():
    # 29 observed days x 10mm; each horizon drops one observed day and
    # adds one forecast day (also 10mm) -> window sum stays 290mm.
    outlook = compute_outlook(_observed(), _forecast_days(), TODAY)
    assert len(outlook) == 14
    for day in outlook:
        assert day["inputs"]["cumulative_rainfall_window_mm"] == 290.0
        assert day["missing_rain_days"] == 0
    assert outlook[0]["observed_rain_days"] == 28
    assert outlook[-1]["observed_rain_days"] == 15
    assert outlook[-1]["forecast_rain_days"] == 14


def test_missing_history_flagged_not_zero_filled():
    outlook = compute_outlook(_observed(days=5), _forecast_days(rain=0.0), TODAY)
    day1 = outlook[0]
    # Only 5 observed + 1 forecast day in window; rest counted missing.
    assert day1["observed_rain_days"] == 5
    assert day1["missing_rain_days"] == 23
    assert day1["confidence"] == "low"
    assert day1["inputs"]["cumulative_rainfall_window_mm"] == 50.0


def test_missing_temp_is_no_data():
    days = _forecast_days()
    days[3]["temp_mean"] = None
    outlook = compute_outlook(_observed(), days, TODAY)
    assert outlook[3]["environmental_score"] is None
    assert outlook[3]["risk_level"] == "NO DATA"
    assert outlook[2]["environmental_score"] is not None


def test_why_high_contributions_sum_to_score():
    res = calculate_environmental_score(28.0, 86.0, 180.0, "2026-12-26", rain_days_count=29)
    contrib = res["score_explanation"]["factor_contributions"]
    assert abs(sum(contrib.values()) - res["environmental_score"]) < 0.05
    assert res["score_explanation"]["why_high"]["top_driver"] == "rainfall"
    direct = factor_contributions(1.0, 1.0, 1.0)
    assert direct == {"rainfall": 50.0, "temperature": 25.0, "humidity": 25.0}


def test_outlook_top_driver_and_confidence_decay():
    outlook = compute_outlook(_observed(), _forecast_days(), TODAY)
    assert outlook[0]["top_driver"] == "rainfall"
    assert outlook[0]["confidence"] == "high"
    assert outlook[-1]["confidence"] in ("medium", "low")


def _mock_payload(n=1):
    loc = {
        "daily": {
            "time": [(TODAY + timedelta(days=h)).isoformat() for h in range(1, 15)],
            "temperature_2m_mean": [28.0] * 14,
            "relative_humidity_2m_mean": [86.0] * 14,
            "precipitation_sum": [5.0] * 14,
        }
    }
    return [loc] * n if n > 1 else loc


def test_cache_and_stale_on_error():
    forecast._cache.clear()
    resp = MagicMock(status_code=200, text="")
    resp.json.return_value = _mock_payload()
    with patch.object(forecast.requests, "get", return_value=resp) as mock_get:
        data, stale = get_forecast_weather([(23.81, 90.41)], TODAY)
        assert stale is False and len(data[0]["days"]) == 14
        # Second call inside TTL: no new upstream request.
        data2, _ = get_forecast_weather([(23.81, 90.41)], TODAY)
        assert mock_get.call_count == 1 and data2 == data
    # Expire the entry, upstream now fails -> stale copy served.
    for entry in forecast._cache.values():
        entry["stored_at"] -= forecast.CACHE_TTL_SECONDS + 1
    with patch.object(forecast.requests, "get", side_effect=RuntimeError("down")):
        data3, stale3 = get_forecast_weather([(23.81, 90.41)], TODAY)
        assert stale3 is True and data3 == data
    forecast._cache.clear()


def test_unavailable_without_cache():
    forecast._cache.clear()
    with patch.object(forecast.requests, "get", side_effect=RuntimeError("down")):
        try:
            get_forecast_weather([(23.81, 90.41)], TODAY)
            raise AssertionError("expected ForecastUnavailable")
        except ForecastUnavailable:
            pass


def test_multi_location_chunked_requests():
    forecast._cache.clear()
    locations = [(23.0 + i * 0.01, 90.0) for i in range(64)]

    def fake_get(url, params=None, headers=None, timeout=None):
        n = len(params["latitude"].split(","))
        assert n <= 16  # ingestion-proven batch size
        # Default route is the Vercel weather proxy (Render egress IP
        # quota exhausted); proxy fixes daily/forecast_days/timezone
        # server-side, so the backend sends ONLY lat/lon.
        assert url == forecast.DEFAULT_FORECAST_PROXY_URL
        assert set(params) == {"latitude", "longitude"}
        assert headers["User-Agent"].startswith("DengueSense/")
        resp = MagicMock(status_code=200, text="")
        resp.json.return_value = _mock_payload(n=n)
        return resp

    with patch.object(forecast.requests, "get", side_effect=fake_get) as mock_get:
        data, stale = get_forecast_weather(locations, TODAY)
        assert mock_get.call_count == 4  # 64 locations / 16 per request
        assert len(data) == 64 and stale is False
        assert all(len(d["days"]) == 14 for d in data)
    forecast._cache.clear()


def test_retry_429_then_success():
    forecast._cache.clear()
    limited = MagicMock(status_code=429, text="rate limited")
    limited.headers = {"Retry-After": "1"}
    ok = MagicMock(status_code=200, text="")
    ok.json.return_value = _mock_payload()
    with patch.object(forecast.requests, "get", side_effect=[limited, ok]) as mock_get, \
         patch.object(forecast.time, "sleep") as mock_sleep:
        data, stale = get_forecast_weather([(23.81, 90.41)], TODAY)
        assert stale is False and len(data[0]["days"]) == 14
        assert mock_get.call_count == 2
        mock_sleep.assert_called_once_with(1.0)
    forecast._cache.clear()


def test_persistent_503_unavailable_and_logged(caplog):
    import logging

    forecast._cache.clear()
    down = MagicMock(status_code=503, text="upstream down")
    down.headers = {}
    with patch.object(forecast.requests, "get", return_value=down) as mock_get, \
         patch.object(forecast.time, "sleep"), \
         caplog.at_level(logging.WARNING, logger="app.forecast"):
        try:
            get_forecast_weather([(23.81, 90.41)], TODAY)
            raise AssertionError("expected ForecastUnavailable")
        except ForecastUnavailable:
            pass
        assert mock_get.call_count == forecast.MAX_ATTEMPTS
    assert "HTTP 503" in caplog.text
    forecast._cache.clear()


def test_forecast_days_slice_drops_today():
    # forecast_days=15 returns today + t+1..t+14; only t+1..t+14 kept.
    forecast._cache.clear()
    loc = {"daily": {
        "time": [(TODAY + timedelta(days=h)).isoformat() for h in range(15)],
        "temperature_2m_mean": [28.0] * 15,
        "relative_humidity_2m_mean": [86.0] * 15,
        "precipitation_sum": [5.0] * 15,
    }}
    resp = MagicMock(status_code=200, text="")
    resp.json.return_value = loc
    with patch.object(forecast.requests, "get", return_value=resp):
        data, _ = get_forecast_weather([(23.81, 90.41)], TODAY)
        dates = [d["date"] for d in data[0]["days"]]
        assert dates[0] == "2026-12-27" and dates[-1] == "2027-01-09"
        assert len(dates) == 14
    forecast._cache.clear()


def _fake_svc(district):
    svc = MagicMock()
    chain = svc.table.return_value.select.return_value
    chain.eq.return_value.maybe_single.return_value.execute.return_value.data = district
    # _observed_rain chain: select().gte().lte().order().range().execute()
    obs = chain.gte.return_value.lte.return_value.order.return_value
    obs.range.return_value.execute.return_value.data = []
    obs.in_.return_value.range.return_value.execute.return_value.data = []
    return svc


def test_forecast_route_public_and_graceful_503():
    from app import create_app
    import app.routes.forecast as routes

    district = {
        "id": "f8bf53ed-62c9-4fb8-a312-959d4afcbc13", "district_code": "BD-05",
        "name_en": "Bagerhat", "name_bn": "বাগেরহাট", "division": "Khulna",
        "centroid_lat": 22.37, "centroid_lon": 89.74,
    }
    app = create_app()
    client = app.test_client()
    weather = [{"days": _forecast_days(), "fetched_at": "2026-12-26T12:00:00+06:00"}]
    with patch.object(routes, "get_service_client", return_value=_fake_svc(district)), \
         patch.object(routes, "get_forecast_weather", return_value=(weather, False)):
        res = client.get(f"/api/districts/{district['id']}/forecast")
        assert res.status_code == 200
        body = res.get_json()
        assert len(body["outlook"]) == 14
        assert body["model_version"] == "v1.2-recall-calibrated"
        assert "not a dengue case forecast" in body["disclaimer"]
    with patch.object(routes, "get_service_client", return_value=_fake_svc(district)), \
         patch.object(routes, "get_forecast_weather", side_effect=ForecastUnavailable("down")):
        res = client.get(f"/api/districts/{district['id']}/forecast")
        assert res.status_code == 503
        assert res.get_json()["outlook"] == []
    # Unknown slug (not a UUID, not a district name) is a clean 404.
    empty_svc = MagicMock()
    empty_svc.table.return_value.select.return_value.execute.return_value.data = []
    with patch.object(routes, "get_service_client", return_value=empty_svc):
        assert client.get("/api/districts/not-a-district/forecast").status_code == 404


def test_proxy_env_override_and_direct_mode(monkeypatch):
    forecast._cache.clear()
    seen = {}

    def fake_get(url, params=None, headers=None, timeout=None):
        seen.update(url=url, params=params)
        resp = MagicMock(status_code=200, text="")
        resp.json.return_value = _mock_payload()
        return resp

    # Empty env = direct Open-Meteo with full param shape (local dev).
    monkeypatch.setenv("FORECAST_PROXY_URL", "")
    with patch.object(forecast.requests, "get", side_effect=fake_get):
        get_forecast_weather([(23.81, 90.41)], TODAY)
    assert seen["url"] == forecast.FORECAST_URL
    assert seen["params"]["forecast_days"] == 15
    assert seen["params"]["timezone"] == "Asia/Dhaka"
    assert "temperature_2m_mean" in seen["params"]["daily"]

    # Custom proxy URL honored, lat/lon only.
    forecast._cache.clear()
    monkeypatch.setenv("FORECAST_PROXY_URL", "https://example.test/api/weather-proxy")
    with patch.object(forecast.requests, "get", side_effect=fake_get):
        get_forecast_weather([(23.81, 90.41)], TODAY)
    assert seen["url"] == "https://example.test/api/weather-proxy"
    assert set(seen["params"]) == {"latitude", "longitude"}
    forecast._cache.clear()
