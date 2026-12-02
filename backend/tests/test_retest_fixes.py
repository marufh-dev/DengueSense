"""Unit tests for the Dec 2026 live-retest fixes (bugs 1–4, 6).

These tests use in-memory fakes for the Supabase client, so they run
without any live credentials or network access.
"""

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.notifications import get_advisory_recipients_preview
from app.routes.districts import _dedupe_weather_by_date


class _Chain:
    """Minimal chainable stand-in for a Supabase table query."""

    def __init__(self, rows):
        self._rows = list(rows)

    def select(self, *args, **kwargs):
        return self

    def order(self, *args, **kwargs):
        return self

    def limit(self, n):
        self._rows = self._rows[:n]
        return self

    def eq(self, col, val):
        self._rows = [r for r in self._rows if r.get(col) == val]
        return self

    def in_(self, col, vals):
        self._rows = [r for r in self._rows if r.get(col) in vals]
        return self

    def execute(self):
        return SimpleNamespace(data=list(self._rows))


class _PreviewSvc:
    def __init__(self, risk_rows, subs):
        self._risk_rows = risk_rows
        self._subs = subs

    def table(self, name):
        if name == "daily_risk_scores":
            return _Chain(self._risk_rows)
        if name == "alert_subscriptions":
            return _Chain(self._subs)
        return _Chain([])


BAGERHAT = "f8bf53ed-62c9-4fb8-a312-959d4afcbc13"
PIROJPUR = "e6da7b42-23cc-4d17-9a67-edbdc543875c"

RISK_ROWS = [
    {"district_id": BAGERHAT, "score_date": "2026-11-27", "risk_level": "HIGH"},
    {"district_id": PIROJPUR, "score_date": "2026-11-27", "risk_level": "HIGH"},
]

# Mirrors the live rows found on 2026-12-01: the citizen test user's
# Bagerhat + Pirojpur subscriptions are is_active=false, while the only
# active subscription is a different user's Pirojpur one.
SUBS = [
    {
        "id": "s1", "district_id": BAGERHAT, "is_active": False,
        "notification_channels": ["email", "telegram"],
        "districts": {"id": BAGERHAT, "name_en": "Bagerhat"},
    },
    {
        "id": "s2", "district_id": PIROJPUR, "is_active": False,
        "notification_channels": ["email", "telegram"],
        "districts": {"id": PIROJPUR, "name_en": "Pirojpur"},
    },
    {
        "id": "s3", "district_id": PIROJPUR, "is_active": True,
        "notification_channels": ["email", "telegram"],
        "districts": {"id": PIROJPUR, "name_en": "Pirojpur"},
    },
]


def test_preview_district_with_only_inactive_subs_reports_them():
    # Bug 1: Bagerhat showed "No active subscribers found" with no
    # explanation. The preview must now say 0 active + 1 inactive.
    svc = _PreviewSvc(RISK_ROWS, SUBS)
    preview = get_advisory_recipients_preview(target_type="district", district_id=BAGERHAT, svc=svc)
    assert preview["subscriber_count"] == 0
    assert preview["inactive_subscriber_count"] == 1
    assert preview["inactive_districts"] == ["Bagerhat"]


def test_preview_district_with_mixed_subs_counts_both():
    svc = _PreviewSvc(RISK_ROWS, SUBS)
    preview = get_advisory_recipients_preview(target_type="district", district_id=PIROJPUR, svc=svc)
    assert preview["subscriber_count"] == 1
    assert preview["inactive_subscriber_count"] == 1
    assert preview["districts_covered"] == ["Pirojpur"]


def test_preview_high_risk_counts_inactive_across_districts():
    svc = _PreviewSvc(RISK_ROWS, SUBS)
    preview = get_advisory_recipients_preview(target_type="high_risk", svc=svc)
    assert preview["subscriber_count"] == 1
    assert preview["inactive_subscriber_count"] == 2
    assert preview["inactive_districts"] == ["Bagerhat", "Pirojpur"]


def test_dedupe_weather_prefers_current_over_reanalysis():
    # Bug 4: the same date appeared twice (reanalysis + current), so
    # charts plotted duplicate x-values.
    rows = [
        {"recorded_date": "2026-11-26", "observation_type": "reanalysis", "temp_mean": 21.0},
        {"recorded_date": "2026-11-26", "observation_type": "current", "temp_mean": 22.1},
        {"recorded_date": "2026-11-25", "observation_type": "reanalysis", "temp_mean": 20.5},
    ]
    deduped = _dedupe_weather_by_date(rows)
    assert [r["recorded_date"] for r in deduped] == ["2026-11-25", "2026-11-26"]
    assert deduped[1]["observation_type"] == "current"
    assert deduped[1]["temp_mean"] == 22.1


def test_dedupe_weather_keeps_reanalysis_when_no_current():
    rows = [
        {"recorded_date": "2026-11-25", "observation_type": "reanalysis", "temp_mean": 20.5},
        {"recorded_date": "2026-11-24", "observation_type": "reanalysis", "temp_mean": 20.1},
    ]
    deduped = _dedupe_weather_by_date(rows)
    assert len(deduped) == 2
    assert deduped[0]["recorded_date"] == "2026-11-24"


def test_dedupe_weather_empty_input():
    assert _dedupe_weather_by_date([]) == []
    assert _dedupe_weather_by_date(None) == []
