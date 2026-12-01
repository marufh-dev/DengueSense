"""Unit tests for the Dec 2026 audit fixes (C2/C5/C7/C13/C14).

These tests use in-memory fakes for the Supabase client, so they run
without any live credentials or network access.
"""

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.risk_scores import get_latest_risk_by_district, get_latest_score_date


class _Query:
    def __init__(self, rows):
        self._rows = rows
        self._range = None

    def select(self, *args, **kwargs):
        return self

    def order(self, *args, **kwargs):
        return self

    def limit(self, n):
        self._rows = self._rows[:n]
        return self

    def range(self, start, end):
        self._range = (start, end)
        return self

    def execute(self):
        rows = self._rows
        if self._range is not None:
            start, end = self._range
            rows = rows[start : end + 1]
        return SimpleNamespace(data=list(rows))


class _FakeSvc:
    def __init__(self, districts, risk_rows):
        self._districts = districts
        self._risk_rows = risk_rows

    def table(self, name):
        if name == "districts":
            return _Query(self._districts)
        return _Query(self._risk_rows)


def test_latest_score_date_returns_newest():
    svc = _FakeSvc([], [{"score_date": "2026-11-27"}, {"score_date": "2026-11-26"}])
    # limit(1) keeps only the first (newest) row
    assert get_latest_score_date(svc) == "2026-11-27"


def test_latest_score_date_none_when_empty():
    assert get_latest_score_date(_FakeSvc([], [])) is None


def test_latest_risk_paginates_past_1000_rows():
    # C2/C13: a single uncapped query returns at most 1000 rows. The
    # helper must keep paging until every district has a latest row.
    districts = [{"id": "d1"}, {"id": "d2"}]
    rows = [{"district_id": "d1", "score_date": "2026-11-27", "risk_level": "HIGH"}] * 1000
    rows.append({"district_id": "d2", "score_date": "2026-11-20", "risk_level": "LOW"})
    svc = _FakeSvc(districts, rows)
    latest = get_latest_risk_by_district(svc)
    assert set(latest) == {"d1", "d2"}
    assert latest["d2"]["score_date"] == "2026-11-20"


def test_latest_risk_keeps_newest_row_per_district():
    svc = _FakeSvc(
        [{"id": "d1"}],
        [
            {"district_id": "d1", "score_date": "2026-11-27", "risk_level": "HIGH"},
            {"district_id": "d1", "score_date": "2026-11-26", "risk_level": "LOW"},
        ],
    )
    latest = get_latest_risk_by_district(svc)
    assert latest["d1"]["score_date"] == "2026-11-27"


def test_pin_within_district():
    from app.routes.reports import _pin_within_district

    # Dhaka centroid, area ~1463 sq km -> allowed radius ~52 km
    assert _pin_within_district(23.81, 90.41, 23.81, 90.41, 1463.0) is True
    # C7 live example: Bagerhat-area pin filed under Dhaka (~150 km away)
    assert _pin_within_district(22.57, 89.98, 23.81, 90.41, 1463.0) is False
    # A nearby border pin (~20 km away) must still be accepted
    assert _pin_within_district(23.95, 90.55, 23.81, 90.41, 1463.0) is True
    # No centroid available: do not block the report
    assert _pin_within_district(22.57, 89.98, None, None, None) is True
