"""Audit safe-batch fixes (2027-01-01): labels, routing, validation, counts."""

import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app
import app.auth as auth_mod
import app.routes.admin as admin_mod
import app.routes.auth_routes as auth_routes_mod
import app.routes.districts as districts_mod
import app.routes.moderation as moderation_mod
from app.routes.admin import _parse_bool, _parse_days_back

ROOT = Path(__file__).resolve().parents[2]
DHAKA = ZoneInfo("Asia/Dhaka")


class FakeQuery:
    def __init__(self, svc, table):
        self.svc, self.table = svc, table
        self.filters = []

    def select(self, *a, **k):
        return self

    def eq(self, col, val):
        self.filters.append(("eq", col, val))
        return self

    def gt(self, col, val):
        self.filters.append(("gt", col, val))
        return self

    def gte(self, col, val):
        self.filters.append(("gte", col, val))
        return self

    def order(self, *a, **k):
        return self

    def limit(self, *a, **k):
        return self

    def range(self, *a, **k):
        return self

    def upsert(self, payload, **k):
        self.svc.upserts.append((self.table, payload, k))
        return self

    def execute(self):
        self.svc.queries.append((self.table, list(self.filters)))
        rows = self.svc.rows.get(self.table, [])
        # Apply eq/gt/gte on ISO strings the way PostgREST would.
        out = []
        for r in rows:
            ok = True
            for op, col, val in self.filters:
                rv = r.get(col)
                if op == "eq" and rv != val:
                    ok = False
                if op == "gt" and not (rv is not None and str(rv) > str(val)):
                    ok = False
                if op == "gte" and not (rv is not None and str(rv) >= str(val)):
                    ok = False
            if ok:
                out.append(r)
        return SimpleNamespace(data=out, count=len(out))


class FakeSvc:
    def __init__(self, rows=None):
        self.rows = rows or {}
        self.queries = []
        self.upserts = []

    def table(self, name):
        return FakeQuery(self, name)


def _client(monkeypatch, role=None):
    if role:
        monkeypatch.setattr(
            auth_mod, "get_optional_user",
            lambda: {"id": "u1", "email": "a@b.c", "role": role},
        )
    return create_app().test_client()


# --- frontend label fixes (source-level, matching existing test style) ---

def test_summary_rain_label_28d_en_bn():
    src = (ROOT / "frontend/src/pages/PublicSummaryPage.jsx").read_text()
    assert "HUMIDITY / 28D RAIN" in src
    assert "২৮ দিনের বৃষ্টি" in src
    assert "21D RAIN" not in src and "২১ দিনের বৃষ্টি" not in src


def test_methodology_humidity_weight_025():
    src = (ROOT / "frontend/src/context/LanguageContext.jsx").read_text()
    assert "Humidity (0.25):" in src and "আর্দ্রতা (০.২৫):" in src
    assert "0.2500" not in src and "০.২৫০০" not in src


def test_admin_log_time_asia_dhaka():
    src = (ROOT / "frontend/src/pages/AdminPage.jsx").read_text()
    assert 'timeZone: "Asia/Dhaka"' in src
    assert '.slice(0, 16).replace("T", " ")' not in src


def test_vercel_trailing_slash_canonical():
    import json
    cfg = json.loads((ROOT / "frontend/vercel.json").read_text())
    assert cfg["trailingSlash"] is False


def test_triage_platelet_raw_normalized_and_fever_clear_clamp():
    src = (ROOT / "frontend/src/pages/TriagePage.jsx").read_text()
    assert "pltRaw / 1000" in src  # 40000/µL -> 40 x10^3/µL -> Group C
    assert 'v === "" ? ""' in src  # fever days can be cleared
    assert "Math.min(21" in src  # ... and is clamped to max


# --- API routing ---

def test_api_trailing_slash_not_404(monkeypatch):
    monkeypatch.setattr(districts_mod, "get_service_client", lambda: FakeSvc({"districts": []}))
    client = _client(monkeypatch)
    assert client.get("/api/districts").status_code == 200
    assert client.get("/api/districts/").status_code == 200


def test_api_405_is_json(monkeypatch):
    client = _client(monkeypatch)
    res = client.delete("/api/districts")
    assert res.status_code == 405
    assert res.is_json and res.get_json()["error"] == "Method not allowed"
    assert "GET" in res.headers.get("Allow", "")


# --- history window + expired approved counts ---

def test_history_days_window_inclusive_count(monkeypatch):
    today = datetime.now(DHAKA).date()
    rows = [
        {"district_id": "d1", "recorded_date": (today - timedelta(days=i)).isoformat(),
         "observation_type": "reanalysis"}
        for i in range(0, 40)
    ]
    svc = FakeSvc({"daily_weather_metrics": rows, "air_quality_metrics": [],
                   "daily_risk_scores": []})
    monkeypatch.setattr(districts_mod, "get_service_client", lambda: svc)
    monkeypatch.setattr(districts_mod, "resolve_district",
                        lambda s, d, f: {"id": "d1", "name_en": "Dhaka"})
    client = _client(monkeypatch)
    body = client.get("/api/districts/dhaka/history?days=30").get_json()
    assert body["coverage"]["weather"]["days"] == 30  # not 31
    assert body["coverage"]["weather"]["first"] == (today - timedelta(days=29)).isoformat()


def test_district_risk_approved_count_excludes_expired(monkeypatch):
    future = (datetime.now(DHAKA) + timedelta(days=5)).isoformat()
    past = (datetime.now(DHAKA) - timedelta(days=5)).isoformat()
    svc = FakeSvc({
        "districts": [{"id": "d1", "name_en": "Dhaka"}],
        "crowd_reports": [
            {"district_id": "d1", "status": "APPROVED", "expires_at": future},
            {"district_id": "d1", "status": "APPROVED", "expires_at": past},
            {"district_id": "d1", "status": "PENDING", "expires_at": future},
        ],
    })
    monkeypatch.setattr(districts_mod, "get_service_client", lambda: svc)
    monkeypatch.setattr(districts_mod, "get_latest_risk_by_district", lambda s: {})
    client = _client(monkeypatch)
    body = client.get("/api/districts/risk").get_json()
    assert body["districts"][0]["approved_reports_count"] == 1


# --- register: password verbatim + no role demotion ---

def test_register_password_not_stripped_and_upsert_no_demote(monkeypatch):
    seen = {}

    class FakeAuth:
        def sign_up(self, payload):
            seen.update(payload)
            return SimpleNamespace(
                user=SimpleNamespace(id="uid-1"), session=None)

    svc = FakeSvc()
    monkeypatch.setattr(auth_routes_mod, "get_anon_client",
                        lambda: SimpleNamespace(auth=FakeAuth()))
    monkeypatch.setattr(auth_routes_mod, "get_service_client", lambda: svc)
    client = _client(monkeypatch)
    res = client.post("/api/auth/register", json={
        "email": "x@example.com", "password": " pass1234 ",
        "display_name": "X"})
    assert res.status_code == 201
    assert seen["password"] == " pass1234 "  # login sends it verbatim
    assert svc.upserts and svc.upserts[0][2].get("ignore_duplicates") is True


# --- moderation filter validation ---

def test_moderation_invalid_status_rejected_not_all(monkeypatch):
    svc = FakeSvc({"crowd_reports": [{"id": "r1", "status": "PENDING"}]})
    monkeypatch.setattr(moderation_mod, "get_service_client", lambda: svc)
    client = _client(monkeypatch, role="moderator")
    assert client.get("/api/moderation/reports?status=BOGUS").status_code == 400
    assert client.get("/api/moderation/reports?status=PENDING&priority=BOGUS").status_code == 400
    ok = client.get("/api/moderation/reports?status=PENDING")
    assert ok.status_code == 200 and len(ok.get_json()["reports"]) == 1


# --- admin parsing guards ---

def test_parse_bool_and_days_back():
    assert _parse_bool("false") is False
    assert _parse_bool("0") is False
    assert _parse_bool("true") is True
    assert _parse_bool(False) is False
    assert _parse_bool(None, default=True) is True
    assert _parse_days_back("abc") == 1
    assert _parse_days_back(None) == 1
    assert _parse_days_back(True) == 1
    assert _parse_days_back(99) == 14
    assert _parse_days_back(3) == 3


def test_admin_trigger_ingest_bad_days_back_no_500(monkeypatch):
    seen = {}
    monkeypatch.setattr(admin_mod, "ingest_weather",
                        lambda days_back, include_air_quality: seen.update(days_back=days_back) or {"status": "ok"})
    client = _client(monkeypatch, role="admin")
    res = client.post("/api/admin/trigger-ingest", json={"days_back": "abc"})
    assert res.status_code == 200 and seen["days_back"] == 1


def test_admin_dispatch_force_string_false(monkeypatch):
    seen = {}
    monkeypatch.setattr(admin_mod, "dispatch_high_risk_alerts",
                        lambda force: seen.update(force=force) or {})
    client = _client(monkeypatch, role="admin")
    res = client.post("/api/admin/dispatch-alerts", json={"force": "false"})
    assert res.status_code == 200 and seen["force"] is False
