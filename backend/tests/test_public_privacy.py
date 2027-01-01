"""Phase 1 public-proof privacy tests (offline, in-memory fakes).

Anonymous callers must receive aggregates only: no individual report
description, coordinates, photo, user id, or email in any public
payload, and writes/admin/moderation stay auth-required.
"""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app

DISTRICT_ID = "11111111-1111-1111-1111-111111111111"
REPORT_ID = "22222222-2222-2222-2222-222222222222"
FUTURE = "2999-01-01T00:00:00+00:00"

TABLES = {
    "districts": [{
        "id": DISTRICT_ID, "district_code": "BD-01", "name_en": "Dhaka",
        "name_bn": "ঢাকা", "division": "Dhaka", "centroid_lat": 23.8,
        "centroid_lon": 90.4, "area_sq_km": 1464,
    }],
    "daily_risk_scores": [{
        "district_id": DISTRICT_ID, "score_date": "2026-12-26",
        "environmental_score": 61.5, "community_signal_score": 15,
        "risk_level": "HIGH", "model_version": "v1-heuristic-1.0",
        "score_explanation": {"status": "OK"},
    }],
    "daily_weather_metrics": [{
        "district_id": DISTRICT_ID, "recorded_date": "2026-12-26",
        "observation_type": "current", "temp_mean": 24.0, "temp_max": 28.0,
        "temp_min": 20.0, "humidity_mean": 70, "rainfall_mm": 2.0,
        "wind_speed": 5.0, "soil_moisture": 0.3,
    }],
    "air_quality_metrics": [{
        "district_id": DISTRICT_ID, "recorded_date": "2026-12-26",
        "pm2_5": 40, "pm10": 60, "european_aqi": 55, "us_aqi": 110,
    }],
    "crowd_reports": [{
        "id": REPORT_ID, "district_id": DISTRICT_ID,
        "report_type": "WATERLOGGING", "generalized_lat": 23.81,
        "generalized_lon": 90.42, "description": "private-ish detail",
        "photo_path": "user/photo.jpg", "status": "APPROVED",
        "is_rain_event": True, "congestion_level": "NONE",
        "priority": "STANDARD", "created_at": "2026-12-25T00:00:00+00:00",
        "expires_at": FUTURE,
    }, {
        # Expired but approved: counts toward the public "(TOTAL)" counter
        # only, not toward per-district active counts/aggregates.
        "id": "33333333-3333-3333-3333-333333333333", "district_id": DISTRICT_ID,
        "report_type": "STAGNANT_WATER", "generalized_lat": 23.82,
        "generalized_lon": 90.43, "description": "expired detail",
        "photo_path": "user/expired.jpg", "status": "APPROVED",
        "is_rain_event": False, "congestion_level": "NONE",
        "priority": "STANDARD", "created_at": "2026-11-01T00:00:00+00:00",
        "expires_at": "2026-11-15T00:00:00+00:00",
    }],
    "report_votes": [],
    "ingestion_logs": [{
        "id": "log1", "job_name": "daily", "status": "success",
        "districts_updated": 64, "records_upserted": 64,
        "missing_districts": [], "error_summary": "internal detail",
        "started_at": "2026-12-26T01:00:00+00:00",
        "completed_at": "2026-12-26T01:00:40+00:00",
    }],
    "data_sources": [{
        "id": "src1", "source_name": "Open-Meteo", "dataset_name": "Weather",
        "source_url": "https://open-meteo.com", "license": "CC BY 4.0",
        "attribution": "Open-Meteo", "description": "weather", "active": True,
    }],
}


class _Query:
    def __init__(self, rows):
        self._rows = list(rows)
        self._count = None
        self._cols = None

    def select(self, *args, **kwargs):
        if kwargs.get("count") == "exact":
            self._count = len(self._rows)
        if args and isinstance(args[0], str) and args[0].strip() != "*":
            self._cols = [c.strip() for c in args[0].split(",") if c.strip()]
        return self

    def _project(self, rows):
        if not self._cols:
            return list(rows)
        return [{c: r.get(c) for c in self._cols} for r in rows]

    def order(self, *args, **kwargs):
        return self

    def limit(self, n):
        self._rows = self._rows[:n]
        return self

    def range(self, start, end):
        self._rows = self._rows[start:end + 1]
        return self

    def eq(self, col, val):
        self._rows = [r for r in self._rows if r.get(col) == val]
        if self._count is not None:
            self._count = len(self._rows)
        return self

    def gt(self, col, val):
        self._rows = [r for r in self._rows if str(r.get(col)) > str(val)]
        if self._count is not None:
            self._count = len(self._rows)
        return self

    def gte(self, col, val):
        self._rows = [r for r in self._rows if str(r.get(col)) >= str(val)]
        return self

    def in_(self, col, vals):
        self._rows = [r for r in self._rows if r.get(col) in vals]
        return self

    def maybe_single(self):
        return self

    def execute(self):
        if self._rows and "maybe" in getattr(self, "_mode", ""):
            pass
        return SimpleNamespace(data=self._project(self._rows), count=self._count)


class _SingleQuery(_Query):
    def execute(self):
        projected = self._project(self._rows)
        return SimpleNamespace(
            data=projected[0] if projected else None, count=self._count
        )


class _FakeSvc:
    def table(self, name):
        rows = TABLES.get(name, [])
        # maybe_single() callers expect .data to be a dict/None
        query = _Query(rows)
        orig_maybe = query.maybe_single

        def maybe_single():
            single = _SingleQuery(query._rows)
            single._count = query._count
            single._cols = query._cols
            return single

        query.maybe_single = maybe_single
        return query


def _client():
    return create_app().test_client()


def _patch_svc():
    fake = _FakeSvc()
    return [
        patch("app.routes.public.get_service_client", return_value=fake),
        patch("app.routes.reports.get_service_client", return_value=fake),
        patch("app.routes.districts.get_service_client", return_value=fake),
        patch("app.routes.data_health.get_service_client", return_value=fake),
    ]


def _run(fn):
    patches = _patch_svc()
    for p in patches:
        p.start()
    try:
        return fn(_client())
    finally:
        for p in patches:
            p.stop()


PRIVATE_KEYS = {"description", "latitude", "longitude", "generalized_lat",
                "generalized_lon", "photo_path", "signed_url", "user_id", "email"}


def _assert_no_private_keys(payload):
    if isinstance(payload, dict):
        assert not (PRIVATE_KEYS & set(payload)), f"private keys leaked: {payload}"
        for value in payload.values():
            _assert_no_private_keys(value)
    elif isinstance(payload, list):
        for item in payload:
            _assert_no_private_keys(item)


def test_public_status_aggregates_only():
    def check(client):
        res = client.get("/api/public/status")
        assert res.status_code == 200
        data = res.get_json()
        assert data["districts_count"] == 1
        # Fixture score 61.5 with a stale stored "HIGH" label: tier is
        # re-derived from the score (60/70/95), so it counts MODERATE.
        assert data["risk_summary"]["MODERATE"] == 1
        assert data["risk_summary"]["HIGH"] == 0
        # total approved incl. expired, matching district totals/(TOTAL) label
        assert data["approved_reports_count"] == 2
        assert data["latest_ingestion"]["districts_updated"] == 64
        _assert_no_private_keys(data)
    _run(check)


def test_anon_reports_aggregate_only():
    def check(client):
        res = client.get("/api/reports?limit=50")
        assert res.status_code == 200
        data = res.get_json()
        assert data["aggregate_only"] is True
        assert data["reports"] == []
        assert data["total"] == 1
        assert data["by_type"] == {"WATERLOGGING": 1}
        _assert_no_private_keys(data)
        assert client.get("/api/reports?mine=true").status_code == 401
    _run(check)


def test_anon_district_detail_count_not_reports():
    def check(client):
        res = client.get(f"/api/districts/{DISTRICT_ID}")
        assert res.status_code == 200
        data = res.get_json()
        assert data["approved_reports"] == []
        # Per-district count is active-only (expired excluded); the
        # public "(TOTAL)" counter above still includes expired.
        assert data["approved_reports_count"] == 1
        _assert_no_private_keys(data)
    _run(check)


def test_anon_photo_denied():
    def check(client):
        assert client.get(f"/api/reports/{REPORT_ID}/photo").status_code == 401
    _run(check)


def test_anon_data_health_no_operational_detail():
    def check(client):
        res = client.get("/api/data-health")
        assert res.status_code == 200
        data = res.get_json()
        assert data["recent_logs"] == []
        assert "error_summary" not in (data["latest_log"] or {})
        assert data["latest_log"]["districts_updated"] == 64
        assert data["data_sources"][0]["source_name"] == "Open-Meteo"
    _run(check)


def test_anon_writes_and_admin_denied():
    client = _client()
    assert client.post("/api/reports", json={}).status_code == 401
    assert client.post(f"/api/reports/{REPORT_ID}/vote", json={"vote": 1}).status_code == 401
    assert client.get("/api/alerts").status_code == 401
    assert client.post("/api/alerts", json={}).status_code == 401
    assert client.get("/api/moderation/reports").status_code == 401
    assert client.get("/api/admin/overview").status_code == 401
    assert client.post("/api/admin/trigger-ingest", json={}).status_code == 401
    assert client.get("/api/auth/me").status_code == 401
