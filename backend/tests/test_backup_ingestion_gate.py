"""Backup-ingestion gate: GitHub must skip when cron-job.org already ran."""

import importlib.util
from datetime import date
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_today_ingested.py"
spec = importlib.util.spec_from_file_location("check_today_ingested", SCRIPT)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)

TODAY = date(2026, 12, 30)


def test_skips_when_today_fully_ingested():
    payload = {"latest_score_date": "2026-12-30", "districts_covered": 64}
    assert gate.decide(payload, TODAY) is True


def test_runs_when_score_date_is_stale():
    payload = {"latest_score_date": "2026-12-29", "districts_covered": 64}
    assert gate.decide(payload, TODAY) is False


def test_runs_when_coverage_partial():
    payload = {"latest_score_date": "2026-12-30", "districts_covered": 63}
    assert gate.decide(payload, TODAY) is False


def test_runs_on_malformed_payload():
    assert gate.decide(None, TODAY) is False
    assert gate.decide({}, TODAY) is False
    assert gate.decide(
        {"latest_score_date": "2026-12-30", "districts_covered": "x"}, TODAY
    ) is False
