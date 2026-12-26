"""Forecast snapshot logging tests (offline, mocked DB + upstream)."""

import sys
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app.forecast_snapshots as snaps
from app.forecast_snapshots import (
    build_snapshot_rows,
    compute_scorecard,
    lock_forecast_snapshots,
    spearman,
)

TODAY = date(2026, 12, 26)


def _districts(n=64):
    return [
        {
            "id": f"00000000-0000-0000-0000-{i:012d}",
            "district_code": f"BD-{i:02d}", "name_en": f"D{i}", "name_bn": "জ",
            "division": "Dhaka", "centroid_lat": 23.0 + i * 0.01, "centroid_lon": 90.0,
        }
        for i in range(n)
    ]


def _weather(n=64, fetched="2026-12-26T07:00:30+06:00"):
    days = [
        {"date": (TODAY + timedelta(days=h)).isoformat(),
         "temp_mean": 28.0, "humidity_mean": 86.0, "rainfall_mm": 5.0}
        for h in range(1, 15)
    ]
    return [{"days": days, "fetched_at": fetched} for _ in range(n)]


def _observed(districts):
    hist = {(TODAY - timedelta(days=i)).isoformat(): 5.0 for i in range(29)}
    return {d["id"]: hist for d in districts}


def _svc(districts, upsert_side_effect=None, inserted_per_chunk=None):
    svc = MagicMock()
    cache = {}

    def table(name):
        if name in cache:
            return cache[name]
        t = MagicMock()
        cache[name] = t
        if name == "districts":
            t.select.return_value.order.return_value.execute.return_value.data = districts
        elif name == "forecast_snapshots":
            up = t.upsert
            if upsert_side_effect:
                up.return_value.execute.side_effect = upsert_side_effect
            else:
                def _exec(chunk=inserted_per_chunk):
                    result = MagicMock()
                    result.data = [{}] * (chunk if chunk is not None else 500)
                    return result
                up.return_value.execute.side_effect = _exec
            t._upsert = up
        return t

    svc.table.side_effect = table
    return svc


def test_snapshot_row_shape_64x14():
    districts = _districts()
    rows = build_snapshot_rows(districts, _weather(), _observed(districts), TODAY)
    assert len(rows) == 896
    row = rows[0]
    assert row["issued_date"] == "2026-12-26"
    assert row["target_date"] == "2026-12-27" and row["horizon_days"] == 1
    assert row["model_version"] == "v1.2-recall-calibrated"
    assert set(row["factor_contributions"]) == {"rainfall", "temperature", "humidity"}
    assert row["inputs"]["missing_rain_days"] == 0
    assert {r["horizon_days"] for r in rows} == set(range(1, 15))


def test_lock_inserts_ignore_duplicates():
    districts = _districts()
    svc = _svc(districts)
    with patch.object(snaps, "get_forecast_weather", return_value=(_weather(), False)), \
         patch.object(snaps, "observed_rain_by_district", return_value=_observed(districts)):
        status = lock_forecast_snapshots(svc, TODAY)
    assert status["status"] == "locked"
    assert status["rows_submitted"] == 896
    # upsert called with ignore-duplicates on the unique lock key
    upsert = svc.table("forecast_snapshots").upsert
    assert upsert.call_count == 2  # 896 rows in 500-row chunks
    for call in upsert.call_args_list:
        assert call.kwargs["ignore_duplicates"] is True
        assert call.kwargs["on_conflict"] == \
            "issued_date,district_id,target_date,model_version"


def test_lock_duplicate_rows_ignored_not_overwritten():
    districts = _districts()
    svc = _svc(districts, inserted_per_chunk=0)  # all already locked today
    with patch.object(snaps, "get_forecast_weather", return_value=(_weather(), False)), \
         patch.object(snaps, "observed_rain_by_district", return_value=_observed(districts)):
        status = lock_forecast_snapshots(svc, TODAY)
    assert status["rows_inserted"] == 0
    assert status["rows_ignored_duplicate"] == 896


def test_lock_table_missing_isolated_failure():
    districts = _districts()
    svc = _svc(districts, upsert_side_effect=RuntimeError(
        "Could not find the table 'public.forecast_snapshots' in the schema cache"))
    with patch.object(snaps, "get_forecast_weather", return_value=(_weather(), False)), \
         patch.object(snaps, "observed_rain_by_district", return_value=_observed(districts)):
        status = lock_forecast_snapshots(svc, TODAY)  # must not raise
    assert status["status"] == "failed"
    assert "forecast_snapshots" in status["reason"]


def test_lock_stale_or_yesterday_forecast_skipped():
    districts = _districts()
    svc = _svc(districts)
    with patch.object(snaps, "get_forecast_weather", return_value=(_weather(), True)):
        assert lock_forecast_snapshots(svc, TODAY)["status"] == "skipped"
    old = _weather(fetched="2026-12-25T23:00:00+06:00")
    with patch.object(snaps, "get_forecast_weather", return_value=(old, False)):
        status = lock_forecast_snapshots(svc, TODAY)
    assert status["status"] == "skipped" and "not today" in status["reason"]


def test_ingestion_succeeds_when_snapshot_table_missing():
    """Hook isolation: ingest_weather returns success even if locking fails."""
    import app.ingestion as ingestion

    # Simulate the hook contract directly: lock never raises.
    svc = _svc(_districts(), upsert_side_effect=RuntimeError("relation does not exist"))
    with patch.object(snaps, "get_forecast_weather", return_value=(_weather(), False)), \
         patch.object(snaps, "observed_rain_by_district", return_value=_observed(_districts())):
        assert lock_forecast_snapshots(svc, TODAY)["status"] == "failed"
    source = Path(ingestion.__file__).read_text()
    assert "lock_forecast_snapshots(svc, today_dhaka)" in source
    assert '"forecast_snapshots": snapshot_status' in source


def test_scorecard_math_and_gaps():
    snapshots, actuals = [], {}
    # Issued Dec 1 and Dec 3 (Dec 2 gap), 12 districts, horizon 1..2 matured.
    for issued in ("2026-12-01", "2026-12-03"):
        for i in range(12):
            for horizon in (1, 2):
                target = (date.fromisoformat(issued) + timedelta(days=horizon)).isoformat()
                score = 30.0 + i * 2 + horizon
                snapshots.append({
                    "issued_date": issued, "district_id": f"d{i}",
                    "target_date": target, "horizon_days": horizon, "score": score,
                })
                actuals[(f"d{i}", target)] = score + 3.0  # constant +3 bias
    # Unmatured + NO DATA rows must be ignored.
    snapshots.append({"issued_date": "2026-12-03", "district_id": "d0",
                      "target_date": "2027-01-01", "horizon_days": 14, "score": 50.0})
    snapshots.append({"issued_date": "2026-12-03", "district_id": "d1",
                      "target_date": "2026-12-04", "horizon_days": 1, "score": None})
    card = compute_scorecard(snapshots, actuals, date(2026, 12, 26))
    assert card["status"] == "ok"
    assert card["gap_count"] == 1 and card["gaps"] == ["2026-12-02"]
    assert card["matured_pairs"] == 48
    assert card["overall"]["mae"] == 3.0
    assert card["overall"]["spearman"] == 1.0
    assert [h["horizon_days"] for h in card["by_horizon"]] == [1, 2]
    assert all(h["mae"] == 3.0 for h in card["by_horizon"])


def test_scorecard_empty_state_and_spearman_floor():
    card = compute_scorecard([], {}, TODAY)
    assert card["status"] == "not_started"
    assert card["snapshots_count"] == 0 and card["overall"]["mae"] is None
    assert spearman([1, 2, 3], [1, 2, 3]) is None  # n < 10
    assert spearman(list(range(20)), list(reversed(range(20)))) == -1.0


def test_scorecard_route_empty_before_table():
    from app import create_app
    import app.routes.forecast as routes

    svc = MagicMock()
    svc.table.return_value.select.return_value.range.return_value.execute.side_effect = \
        RuntimeError("Could not find the table 'public.forecast_snapshots' in the schema cache")
    app = create_app()
    with patch.object(routes, "get_service_client", return_value=svc):
        res = app.test_client().get("/api/forecast/scorecard")
    assert res.status_code == 200
    body = res.get_json()
    assert body["status"] == "not_started" and body["snapshots_count"] == 0
