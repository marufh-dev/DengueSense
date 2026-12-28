"""Phase 4 impact counters + bulletin tests (offline fakes).

Counters must be exact live counts with zero PII; the bulletin must
be a human-approval draft built only from the rows provided.
"""

import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app
from app.impact import build_bulletin, get_impact_counters

D1 = "11111111-1111-1111-1111-111111111111"
D2 = "22222222-2222-2222-2222-222222222222"
TODAY = date(2026, 12, 26)

TABLES = {
    "districts": [
        {"id": D1, "name_en": "Dhaka", "name_bn": "ঢাকা", "division": "Dhaka",
         "centroid_lat": 23.8, "centroid_lon": 90.4},
        {"id": D2, "name_en": "Pirojpur", "name_bn": "পিরোজপুর", "division": "Barishal",
         "centroid_lat": 22.58, "centroid_lon": 89.97},
    ],
    "alert_subscriptions": [
        {"id": "s1", "user_id": "user-a", "district_id": D1, "is_active": True,
         "email": "a@example.com", "telegram_chat_id": "123"},
        {"id": "s2", "user_id": "user-a", "district_id": D2, "is_active": True,
         "email": "a@example.com", "telegram_chat_id": "123"},
        {"id": "s3", "user_id": "user-b", "district_id": D1, "is_active": True,
         "email": "b@example.com", "telegram_chat_id": "456"},
        {"id": "s4", "user_id": "user-c", "district_id": D1, "is_active": False,
         "email": "c@example.com", "telegram_chat_id": "789"},
    ],
    "notification_history": [
        {"id": "n1", "status": "sent", "channel": "telegram", "message": "x"},
        {"id": "n2", "status": "sent", "channel": "email", "message": "y"},
        {"id": "n3", "status": "failed", "channel": "email", "message": "z"},
    ],
    "crowd_reports": [
        {"id": "r1", "district_id": D1, "status": "APPROVED", "description": "d1"},
        {"id": "r2", "district_id": D1, "status": "APPROVED", "description": "d2"},
        {"id": "r3", "district_id": D2, "status": "PENDING", "description": "d3"},
    ],
    "forecast_snapshots": [{"id": i} for i in range(5)],
    "ingestion_logs": [
        {"id": "l1", "status": "success", "completed_at": "2026-12-24T01:00:00+00:00"},
        {"id": "l2", "status": "success", "completed_at": "2026-12-25T01:00:00+00:00"},
        {"id": "l3", "status": "success", "completed_at": "2026-12-26T01:00:00+00:00"},
        {"id": "l4", "status": "failed", "completed_at": "2026-12-23T01:00:00+00:00"},
    ],
    "daily_risk_scores": [
        {"district_id": D1, "score_date": "2026-12-26", "environmental_score": 61.5,
         "community_signal_score": 0, "risk_level": "MODERATE",
         "model_version": "v1.2-recall-calibrated", "score_explanation": {}},
        {"district_id": D2, "score_date": "2026-12-26", "environmental_score": 40.0,
         "community_signal_score": 0, "risk_level": "LOW",
         "model_version": "v1.2-recall-calibrated", "score_explanation": {}},
        {"district_id": D1, "score_date": "2026-12-19", "environmental_score": 50.0,
         "community_signal_score": 0, "risk_level": "LOW",
         "model_version": "v1.2-recall-calibrated", "score_explanation": {}},
        {"district_id": D2, "score_date": "2026-12-19", "environmental_score": 44.0,
         "community_signal_score": 0, "risk_level": "LOW",
         "model_version": "v1.2-recall-calibrated", "score_explanation": {}},
    ],
    "daily_weather_metrics": [],
}

PRIVATE_KEYS = {"user_id", "email", "telegram_chat_id", "description",
                "photo_path", "generalized_lat", "generalized_lon", "message"}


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

    def order(self, col, desc=False):
        self._rows.sort(key=lambda r: str(r.get(col)), reverse=desc)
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

    def gte(self, col, val):
        self._rows = [r for r in self._rows if str(r.get(col)) >= str(val)]
        return self

    def lte(self, col, val):
        self._rows = [r for r in self._rows if str(r.get(col)) <= str(val)]
        return self

    def in_(self, col, vals):
        self._rows = [r for r in self._rows if r.get(col) in vals]
        return self

    def maybe_single(self):
        return self

    def execute(self):
        return SimpleNamespace(data=self._project(self._rows), count=self._count)


class _FakeSvc:
    def __init__(self, tables=None):
        self._tables = tables if tables is not None else TABLES

    def table(self, name):
        if name not in self._tables:
            raise Exception(f"relation public.{name} does not exist")
        return _Query(self._tables[name])


def _assert_no_pii(payload):
    if isinstance(payload, dict):
        assert not (PRIVATE_KEYS & set(payload)), f"PII leaked: {payload}"
        for v in payload.values():
            _assert_no_pii(v)
    elif isinstance(payload, list):
        for item in payload:
            _assert_no_pii(item)
    elif isinstance(payload, str):
        assert "@example.com" not in payload


def test_impact_counters_exact_and_private():
    data = get_impact_counters(_FakeSvc(), today=TODAY)
    assert data["districts_covered"] == 2
    assert data["alert_subscribers"] == 2          # distinct active users
    assert data["alert_subscriptions"] == 3        # active rows only
    assert data["subscriber_districts"] == 2
    assert data["alerts_delivered"] == 2           # status=sent only
    assert data["verified_reports"] == 2           # APPROVED only
    assert data["districts_with_verified_reports"] == 1
    assert data["forecasts_locked"] == 5
    assert data["ingestion_success_days"] == 3
    assert data["ingestion_streak_days"] == 3
    assert data["days_live"] == 3                  # Dec 24..26 inclusive
    assert data["model_version"] == "v1.2-recall-calibrated"
    _assert_no_pii(data)


def test_impact_counters_honest_zeros_and_missing_snapshot_table():
    tables = {k: [] for k in TABLES}
    tables["districts"] = TABLES["districts"]
    del tables["forecast_snapshots"]  # table not created yet
    data = get_impact_counters(_FakeSvc(tables), today=TODAY)
    assert data["alert_subscribers"] == 0
    assert data["alerts_delivered"] == 0
    assert data["verified_reports"] == 0
    assert data["forecasts_locked"] == 0
    assert any("not created" in n for n in data["notes"])
    _assert_no_pii(data)


def _fake_weather(locations, today):
    days = [{
        "date": f"2026-12-{27 + i}" if i < 5 else f"2027-01-{i - 4:02d}",
        "temp_mean": 24.0, "humidity_mean": 80, "rainfall_mm": 1.0,
    } for i in range(14)]
    return [{"days": days, "fetched_at": "2026-12-26T00:00:00+06:00"}
            for _ in locations], False


def test_bulletin_shape_and_draft_gate():
    with patch("app.impact.get_forecast_weather", side_effect=_fake_weather):
        b = build_bulletin(_FakeSvc(), today=TODAY)
    assert b["status"] == "draft"
    assert b["requires_human_approval"] is True
    assert b["date"] == "2026-12-26"
    assert b["top5_risk_districts"][0]["name_en"] == "Dhaka"
    assert b["top5_risk_districts"][0]["change_7d"] == 11.5
    assert b["week_ago_date"] == "2026-12-19"
    # biggest_risers holds ONLY positive deltas; the full top-by-delta
    # list (incl. falling Dhaka) lives in outlook_14d.
    assert len(b["outlook_14d"]) == 2
    assert all(i["delta_14d"] > 0 for i in b["biggest_risers_14d"])
    assert len(b["biggest_risers_14d"]) == 1
    assert b["validation"]["outbreak_auc"] == 0.736
    assert "AUC 0.736" in b["text_en"]
    assert "ঢাকা" in b["text_bn"]
    assert "not a forecast of confirmed cases" in b["text_en"]
    assert b["impact"]["verified_reports"] == 2
    _assert_no_pii(b)


def test_bulletin_degrades_without_forecast_or_history():
    tables = dict(TABLES)
    tables["daily_risk_scores"] = TABLES["daily_risk_scores"][:2]  # no week-ago
    from app.forecast import ForecastUnavailable
    with patch("app.impact.get_forecast_weather",
               side_effect=ForecastUnavailable("down")):
        b = build_bulletin(_FakeSvc(tables), today=TODAY)
    assert b["biggest_risers_14d"] == []
    assert b["outlook_14d"] == []
    assert any("outlook" in n for n in b["notes"])
    assert any("no stored scores" in n for n in b["notes"])
    assert "Outlook unavailable" in b["text_en"]


def test_public_impact_and_bulletin_routes():
    fake = _FakeSvc()
    with patch("app.routes.public.get_service_client", return_value=fake), \
         patch("app.impact.get_forecast_weather", side_effect=_fake_weather):
        client = create_app().test_client()
        res = client.get("/api/public/impact")
        assert res.status_code == 200
        assert res.get_json()["alert_subscribers"] == 2
        _assert_no_pii(res.get_json())
        res = client.get("/api/public/bulletin/latest")
        assert res.status_code == 200
        assert res.get_json()["requires_human_approval"] is True
        _assert_no_pii(res.get_json())


def _bulletin_with_deltas(deltas):
    from app.impact import _render_text, PREVENTION_ACTIONS, VALIDATION
    b = {
        "date": "2026-12-28", "districts_covered": 64,
        "latest_score_date": "2026-12-28", "top5_risk_districts": [],
        "biggest_risers_14d": [{
            "name_en": f"D{i}", "name_bn": None, "current_score": 50.0,
            "day14_score": 50.0 + d, "delta_14d": d,
            "peak_score": 55.0, "peak_date": "2027-01-10",
        } for i, d in enumerate(deltas)],
        "prevention_actions": PREVENTION_ACTIONS, "validation": VALIDATION,
    }
    return _render_text(b, "en"), _render_text(b, "bn")


def test_bulletin_heading_matches_delta_direction():
    en, bn = _bulletin_with_deltas([-5.0, -1.0])
    assert "14-day outlook (suitability falling):" in en
    assert "উপযোগিতা কমছে" in bn and "বাড়তে পারে" not in bn
    en, bn = _bulletin_with_deltas([5.0, 1.0])
    assert "Biggest risers" in en and "বাড়তে পারে" in bn
    for deltas in ([5.0, -1.0], [0.0], []):  # mixed / flat / empty = neutral
        en, bn = _bulletin_with_deltas(deltas)
        assert "14-day outlook:" in en and "falling" not in en
        assert "আগামী ১৪ দিনের আউটলুক:" in bn
