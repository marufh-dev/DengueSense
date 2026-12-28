"""Audit 2026-12-28 backend fixes (offline fakes, no DB/network).

Covers: forecast ``rising`` positive-delta only (+ additive
``outlook``), district slug lookup alongside UUID, report-submit
coordinate/district-mismatch validation, and EDSI tier consistency
(60/70/95) re-derived from the score at read time.
"""

import math
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flask import g

from app import create_app
from app.district_lookup import resolve_district, slugify_district_name
from app.risk_engine import classify_risk_level
from app.risk_scores import get_latest_risk_by_district, normalize_risk_row
from app.routes.reports import _coordinates_within_bangladesh, _pin_within_district

DHAKA_ID = "11111111-1111-1111-1111-111111111111"
BARISHAL_ID = "22222222-2222-2222-2222-222222222222"
COXS_ID = "33333333-3333-3333-3333-333333333333"
FUTURE = "2999-01-01T00:00:00+00:00"

DISTRICTS = [
    {"id": DHAKA_ID, "district_code": "BD-01", "name_en": "Dhaka",
     "name_bn": "ঢাকা", "division": "Dhaka", "centroid_lat": 23.81,
     "centroid_lon": 90.41, "area_sq_km": 1463.0},
    {"id": BARISHAL_ID, "district_code": "BD-02", "name_en": "Barishal",
     "name_bn": "বরিশাল", "division": "Barishal", "centroid_lat": 22.70,
     "centroid_lon": 90.35, "area_sq_km": 2791.0},
    {"id": COXS_ID, "district_code": "BD-03", "name_en": "Cox's Bazar",
     "name_bn": "কক্সবাজার", "division": "Chattogram", "centroid_lat": 21.45,
     "centroid_lon": 92.0, "area_sq_km": 2492.0},
]


class _Query:
    def __init__(self, svc, table):
        self._svc = svc
        self._table = table
        self._rows = list(svc.tables.get(table, []))
        self._count = None
        self._cols = None
        self._single = False
        self._insert = None

    def select(self, *args, **kwargs):
        if kwargs.get("count") == "exact":
            self._count = len(self._rows)
        if args and isinstance(args[0], str) and args[0].strip() != "*":
            self._cols = [c.strip() for c in args[0].split(",") if c.strip()]
        return self

    def insert(self, row):
        self._insert = dict(row)
        return self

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

    def gt(self, col, val):
        self._rows = [r for r in self._rows if str(r.get(col)) > str(val)]
        return self

    def gte(self, col, val):
        self._rows = [r for r in self._rows if str(r.get(col)) >= str(val)]
        return self

    def in_(self, col, vals):
        self._rows = [r for r in self._rows if r.get(col) in vals]
        return self

    def maybe_single(self):
        self._single = True
        return self

    def _project(self, rows):
        if not self._cols:
            return [dict(r) for r in rows]
        return [{c: r.get(c) for c in self._cols} for r in rows]

    def execute(self):
        if self._insert is not None:
            row = {
                "id": f"report-{len(self._svc.tables.get(self._table, [])) + 1}",
                "status": "PENDING",
                "created_at": "2026-12-28T00:00:00+00:00",
                **self._insert,
            }
            self._svc.tables.setdefault(self._table, []).append(row)
            return SimpleNamespace(data=[row], count=1)
        projected = self._project(self._rows)
        if self._single:
            return SimpleNamespace(
                data=projected[0] if projected else None, count=self._count
            )
        return SimpleNamespace(data=projected, count=self._count)


class _FakeSvc:
    def __init__(self, tables=None):
        self.tables = tables if tables is not None else {"districts": list(DISTRICTS)}

    def table(self, name):
        return _Query(self, name)


# --- district slug lookup -------------------------------------------------

def test_slugify_district_names():
    assert slugify_district_name("Dhaka") == "dhaka"
    assert slugify_district_name("Cox's Bazar") == "coxs-bazar"
    assert slugify_district_name("Chapai Nawabganj") == "chapainawabganj"
    assert slugify_district_name("  Barisal ") == "barishal"  # alias canonical


def test_resolve_district_uuid_and_slug():
    svc = _FakeSvc()
    fields = "id, name_en, centroid_lat, centroid_lon"
    assert resolve_district(svc, DHAKA_ID, fields)["name_en"] == "Dhaka"
    assert resolve_district(svc, "dhaka", fields)["id"] == DHAKA_ID
    assert resolve_district(svc, "Dhaka", fields)["id"] == DHAKA_ID
    assert resolve_district(svc, "coxs-bazar", fields)["id"] == COXS_ID
    assert resolve_district(svc, "cox-bazar", fields)["id"] == COXS_ID
    # Alternate spelling resolves to the stored Barishal row.
    assert resolve_district(svc, "barisal", fields)["id"] == BARISHAL_ID
    assert resolve_district(svc, "barishal", fields)["id"] == BARISHAL_ID
    assert resolve_district(svc, "not-a-district", fields) is None
    assert resolve_district(svc, "", fields) is None
    assert resolve_district(svc, "99999999-9999-9999-9999-999999999999", fields) is None


def _district_tables():
    return {
        "districts": list(DISTRICTS),
        # Stale stored tier: 61.5 is MODERATE under 60/70/95, not HIGH.
        "daily_risk_scores": [{
            "district_id": DHAKA_ID, "score_date": "2026-12-28",
            "environmental_score": 61.5, "community_signal_score": 0,
            "risk_level": "HIGH", "model_version": "v1.2-recall-calibrated",
            "score_explanation": {"status": "HIGH"},
        }],
        "daily_weather_metrics": [],
        "air_quality_metrics": [],
        "crowd_reports": [],
    }


def test_district_detail_by_slug_and_uuid_tier_consistent():
    fake = _FakeSvc(_district_tables())
    with patch("app.routes.districts.get_service_client", return_value=fake):
        client = create_app().test_client()
        for ident in ("dhaka", DHAKA_ID):
            res = client.get(f"/api/districts/{ident}")
            assert res.status_code == 200, ident
            body = res.get_json()
            assert body["district"]["id"] == DHAKA_ID
            assert body["latest_risk"]["environmental_score"] == 61.5
            assert body["latest_risk"]["risk_level"] == "MODERATE"
            assert body["latest_risk"]["score_explanation"]["status"] == "MODERATE"
        assert client.get("/api/districts/not-a-district").status_code == 404
        hist = client.get("/api/districts/dhaka/history?days=30")
        assert hist.status_code == 200
        assert hist.get_json()["district"]["id"] == DHAKA_ID
        assert hist.get_json()["risk_history"][0]["risk_level"] == "MODERATE"


# --- EDSI tier consistency --------------------------------------------------

def test_tier_boundaries_and_nonfinite():
    assert classify_risk_level(59.99) == "LOW"
    assert classify_risk_level(60.0) == "MODERATE"
    assert classify_risk_level(69.99) == "MODERATE"
    assert classify_risk_level(70.0) == "HIGH"
    assert classify_risk_level(94.99) == "HIGH"
    assert classify_risk_level(95.0) == "CRITICAL"
    assert classify_risk_level(None) == "NO DATA"
    assert classify_risk_level(math.nan) == "NO DATA"
    assert classify_risk_level(math.inf) == "NO DATA"


def test_normalize_risk_row_overrides_stale_stored_tier():
    for score, stored, expected in [
        (45.0, "CRITICAL", "LOW"),
        (61.5, "HIGH", "MODERATE"),
        (72.0, "MODERATE", "HIGH"),
        (96.0, "HIGH", "CRITICAL"),
        (None, "HIGH", "NO DATA"),
    ]:
        row = normalize_risk_row(
            {"environmental_score": score, "risk_level": stored,
             "score_explanation": {"status": stored}}
        )
        assert row["risk_level"] == expected
        assert row["score_explanation"]["status"] == expected
    assert normalize_risk_row(None) is None


def test_latest_risk_by_district_normalizes_tiers():
    svc = _FakeSvc({
        "districts": [{"id": DHAKA_ID}, {"id": BARISHAL_ID}],
        "daily_risk_scores": [
            {"district_id": DHAKA_ID, "score_date": "2026-12-28",
             "environmental_score": 61.5, "risk_level": "HIGH"},
            {"district_id": BARISHAL_ID, "score_date": "2026-12-28",
             "environmental_score": 96.0, "risk_level": "LOW"},
        ],
    })
    latest = get_latest_risk_by_district(svc)
    assert latest[DHAKA_ID]["risk_level"] == "MODERATE"
    assert latest[BARISHAL_ID]["risk_level"] == "CRITICAL"


# --- forecast rising: positive delta only -----------------------------------

def _outlook(day14_score):
    return [{
        "date": f"2027-01-{h:02d}", "horizon_days": h,
        "environmental_score": day14_score if h == 14 else 50.0,
        "risk_level": classify_risk_level(day14_score if h == 14 else 50.0),
        "top_driver": "rainfall", "confidence": "medium",
    } for h in range(1, 15)]


def _summary_client(day14_scores, current_scores):
    import app.routes.forecast as routes

    fake = _FakeSvc()
    weather = [{"days": [{}] * 14, "fetched_at": "2026-12-28T00:00:00+06:00"}
               for _ in DISTRICTS]
    outlooks = iter(_outlook(s) for s in day14_scores)
    latest = {
        d["id"]: {"environmental_score": c}
        for d, c in zip(DISTRICTS, current_scores)
    }
    patches = [
        patch.object(routes, "get_service_client", return_value=fake),
        patch.object(routes, "get_forecast_weather", return_value=(weather, False)),
        patch.object(routes, "_observed_rain", return_value={}),
        patch.object(routes, "get_latest_risk_by_district", return_value=latest),
        patch.object(routes, "compute_outlook", side_effect=lambda *a: next(outlooks)),
    ]
    for p in patches:
        p.start()
    try:
        res = create_app().test_client().get("/api/forecast/summary")
    finally:
        for p in patches:
            p.stop()
    assert res.status_code == 200
    return res.get_json()


def test_forecast_summary_rising_positive_only():
    # Summary queries districts ordered by name_en: Barishal -3,
    # Cox's Bazar flat, Dhaka +5 (current scores all 50).
    body = _summary_client([47.0, 50.0, 55.0], [50.0, 50.0, 50.0])
    assert [i["name_en"] for i in body["rising"]] == ["Dhaka"]
    assert all(i["delta_14d"] > 0 for i in body["rising"])
    assert [i["delta_14d"] for i in body["outlook"]] == [5.0, 0.0, -3.0]


def test_forecast_summary_all_falling_rising_empty_outlook_present():
    body = _summary_client([45.0, 49.0, 47.0], [50.0, 50.0, 50.0])
    assert body["rising"] == []
    assert [i["delta_14d"] for i in body["outlook"]] == [-1.0, -3.0, -5.0]


def test_district_forecast_by_slug():
    import app.routes.forecast as routes

    fake = _FakeSvc()
    weather = [{"days": [{}] * 14, "fetched_at": "2026-12-28T00:00:00+06:00"}]
    with patch.object(routes, "get_service_client", return_value=fake), \
         patch.object(routes, "get_forecast_weather", return_value=(weather, False)), \
         patch.object(routes, "_observed_rain", return_value={}), \
         patch.object(routes, "compute_outlook", return_value=_outlook(55.0)):
        client = create_app().test_client()
        res = client.get("/api/districts/dhaka/forecast")
        assert res.status_code == 200
        assert res.get_json()["district"]["id"] == DHAKA_ID
        assert client.get("/api/districts/not-a-district/forecast").status_code == 404


# --- report submit validation ----------------------------------------------

def test_coordinate_and_pin_validation_units():
    assert _coordinates_within_bangladesh(23.81, 90.41) is True   # Dhaka
    assert _coordinates_within_bangladesh(22.70, 90.35) is True   # Barishal
    assert _coordinates_within_bangladesh(28.61, 77.21) is False  # Delhi
    assert _coordinates_within_bangladesh(90.41, 23.81) is False  # swapped
    assert _coordinates_within_bangladesh(math.nan, 90.41) is False
    assert _coordinates_within_bangladesh(23.81, math.inf) is False
    # Dhaka label + Barishal coords (~123 km) is a far mismatch.
    assert _pin_within_district(22.70, 90.35, 23.81, 90.41, 1463.0) is False
    # Legit Dhaka pin and a nearby border pin still pass.
    assert _pin_within_district(23.81, 90.41, 23.81, 90.41, 1463.0) is True
    assert _pin_within_district(23.95, 90.55, 23.81, 90.41, 1463.0) is True


def _post_report(fake, payload, user_id="audit-user-1"):
    def fake_user():
        g.current_user = {"id": user_id, "email": "a@example.com", "role": "citizen"}
        return g.current_user

    with patch("app.auth.get_optional_user", side_effect=fake_user), \
         patch("app.routes.reports.get_service_client", return_value=fake):
        return create_app().test_client().post("/api/reports", json=payload)


def _report_payload(**overrides):
    payload = {
        "district_id": DHAKA_ID,
        "report_type": "STAGNANT_WATER",
        "description": "Standing water beside the road for several days.",
        "latitude": 23.81,
        "longitude": 90.41,
    }
    payload.update(overrides)
    return payload


def test_report_submit_rejects_far_district_mismatch_and_outside_bd():
    fake = _FakeSvc({**_district_tables(), "crowd_reports": []})
    # Dhaka selected, pin in Barishal.
    res = _post_report(fake, _report_payload(latitude=22.70, longitude=90.35))
    assert res.status_code == 400
    assert "outside the selected district" in res.get_json()["error"]
    # Outside Bangladesh entirely.
    res = _post_report(fake, _report_payload(latitude=28.61, longitude=77.21))
    assert res.status_code == 400
    assert "within Bangladesh" in res.get_json()["error"]
    # Unresolvable district id: clean 400, not a 500.
    res = _post_report(fake, _report_payload(district_id="not-a-district"))
    assert res.status_code == 400
    assert "Invalid district_id" in res.get_json()["error"]
    assert fake.tables["crowd_reports"] == []  # nothing inserted


def test_report_submit_legit_uuid_and_slug_district():
    fake = _FakeSvc({**_district_tables(), "crowd_reports": []})
    res = _post_report(fake, _report_payload())
    assert res.status_code == 201
    assert res.get_json()["report"]["district_id"] == DHAKA_ID
    # Slug district_id resolves to the same UUID (different type avoids
    # the 24h duplicate rule).
    res = _post_report(
        fake, _report_payload(district_id="dhaka", report_type="WATERLOGGING")
    )
    assert res.status_code == 201
    assert res.get_json()["report"]["district_id"] == DHAKA_ID
