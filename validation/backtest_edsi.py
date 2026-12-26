#!/usr/bin/env python3
"""Backtest DengueSense EDSI against DGHS district admissions (Phase 2).

Dataset (NOT committed; download separately, see validation/README.md):
  "Daily District-Level Dengue Dataset of Bangladesh" by Md Nakib Nasrullah,
  Kaggle, CC BY-SA 4.0. Admissions: DGHS. Weather: Open-Meteo historical
  (district-centre coordinates). Coverage 2021-12-13..2026-12-01, 64 districts.

Method, fixed before looking at results:
  * Headline EDSI is v1.0 (rain .4375/temp .3125/RH .25, tiers
    30/55/75): production component curves with explicit v1.0 weights,
    temp(t), RH(t), rainfall summed t-21..t inclusive (22 days), as
    production computed it before the Phase 2.5 recalibration. Explicit
    constants keep v1.0 reproducible after production moved to
    v1.1-calibrated. Full 22-day window required.
  * The recalibration section merges validation/tuning.json (train-only
    selection) and validation/recalibration-results.json (single
    held-out comparison) produced by validation/recalibrate_edsi.py;
    run that script's --phase tune then --phase final first. The
    recalibration_recall section likewise merges tuning-recall.json and
    recalibration-recall-results.json from
    validation/recalibrate_recall_edsi.py (Phase 2.6 recall-protecting
    protocol; test period previously inspected once — see its
    docstring disclosure).
  * Lead-time outcome: admissions summed over the 7 days starting t+lag,
    lag in {0,7,14,21,28}. All 7 outcome days must be non-missing, so the
    weather window ends before the outcome window for lag >= 1.
  * Outbreak week: ISO district-week admissions above that district's own
    75th percentile of weekly admissions computed on 2022-2024 only
    (train period). Headline classification metrics are reported on the
    held-out test period 2025-2026; full-period numbers are also emitted.
  * Predictor for week w is mean EDSI over week w-2 (two-week lead).
    Baselines use the same lead: persistence = admissions in week w-2,
    seasonal-naive = admissions in the same ISO week of the previous year,
    rain-only = 22-day rainfall sum at the end of week w-2.
  * Missing admissions are excluded, never zero-filled.

Pure standard library + the production scoring import. Run with the repo
venv:  .venv/bin/python validation/backtest_edsi.py [--data PATH]
PATH may be the Kaggle zip or a directory of per-district CSVs.
Writes validation/results.json and prints headline metrics.
"""

import argparse
import csv
import io
import json
import math
import os
import statistics
import sys
import zipfile
from collections import defaultdict
from datetime import date, timedelta

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "backend"))
from app.risk_engine import (  # noqa: E402
    humidity_suitability,
    rainfall_suitability,
    temperature_suitability,
)

# EDSI v1.0 constants (pre-recalibration production config).
V1_WEIGHTS = {"rainfall": 0.4375, "temperature": 0.3125, "humidity": 0.25}

DEFAULT_DATA = os.path.expanduser(
    "~/workspace/denguesense-validation-data/kaggle-dengue.zip"
)
LAGS = [0, 7, 14, 21, 28]
TRAIN_YEARS = (2022, 2024)
TEST_START = date(2025, 1, 1)


def load_rows(path):
    """Return {district: {date: row}} from the Kaggle zip or a CSV directory."""
    panels = defaultdict(dict)
    if zipfile.is_zipfile(path):
        z = zipfile.ZipFile(path)
        sources = [
            (n, io.TextIOWrapper(z.open(n), encoding="utf-8-sig"))
            for n in z.namelist()
            if "/" not in n and n.endswith(".csv")
        ]
    else:
        sources = [
            (n, open(os.path.join(path, n), encoding="utf-8-sig"))
            for n in sorted(os.listdir(path))
            if n.endswith(".csv")
        ]
    for _name, fh in sources:
        for r in csv.DictReader(fh):
            d = date.fromisoformat(r["date"])
            adm = r["dengue_new_admissions"]
            panels[r["district"]][d] = {
                "temp": float(r["temperature_2m_mean_c"]),
                "rh": float(r["relative_humidity_2m_mean_pct"]),
                "rain": float(r["rainfall_total_mm"]),
                "adm": None if adm in ("", "NA") else float(adm),
            }
    return panels


def build_edsi(panels):
    """EDSI per district-day using the exact production scoring function."""
    edsi, rain22 = {}, {}
    for district, days in panels.items():
        dates = sorted(days)
        rain_prefix = {}
        running = 0.0
        for d in dates:
            running += days[d]["rain"]
            rain_prefix[d] = running
        for d in dates:
            start = d - timedelta(days=21)
            if start not in days or (start - timedelta(days=1)) not in rain_prefix and start != dates[0]:
                continue
            # require the full 22-day window present and contiguous
            if (d - dates[0]).days < 21:
                continue
            before = rain_prefix.get(start - timedelta(days=1), 0.0)
            cum_rain = rain_prefix[d] - before
            score = round(100.0 * (
                V1_WEIGHTS["rainfall"] * rainfall_suitability(cum_rain)
                + V1_WEIGHTS["temperature"] * temperature_suitability(days[d]["temp"])
                + V1_WEIGHTS["humidity"] * humidity_suitability(days[d]["rh"])
            ), 2)
            edsi[(district, d)] = score
            rain22[(district, d)] = cum_rain
    return edsi, rain22


def ranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    out = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            out[order[k]] = avg
        i = j + 1
    return out


def pearson(xs, ys):
    n = len(xs)
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    return num / den if den else None


def spearman(xs, ys):
    return pearson(ranks(xs), ranks(ys))


def auc(scores, labels):
    pos = [s for s, y in zip(scores, labels) if y == 1]
    neg = [s for s, y in zip(scores, labels) if y == 0]
    if not pos or not neg:
        return None
    r = ranks(scores)
    rank_pos = sum(ri for ri, y in zip(r, labels) if y == 1)
    return (rank_pos - len(pos) * (len(pos) + 1) / 2.0) / (len(pos) * len(neg))


def average_precision(scores, labels):
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    hits, total_pos, ap = 0, sum(labels), 0.0
    for k, i in enumerate(order, start=1):
        if labels[i] == 1:
            hits += 1
            ap += hits / k
    return ap / total_pos if total_pos else None


def percentile(values, q):
    s = sorted(values)
    if not s:
        return None
    pos = q * (len(s) - 1)
    lo, hi = math.floor(pos), math.ceil(pos)
    if lo == hi:
        return s[int(pos)]
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def week_key(d):
    iso = d.isocalendar()
    return (iso[0], iso[1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=DEFAULT_DATA)
    ap.add_argument("--out", default=os.path.join(REPO, "validation", "results.json"))
    args = ap.parse_args()

    panels = load_rows(args.data)
    districts = sorted(panels)
    all_dates = sorted({d for days in panels.values() for d in days})
    edsi, rain22 = build_edsi(panels)

    # ---- dataset card facts ----
    adm_by_year, missing_by_year = defaultdict(float), defaultdict(int)
    district_totals = {}
    for district, days in panels.items():
        total = 0.0
        for d, r in days.items():
            if r["adm"] is None:
                missing_by_year[d.year] += 1
            else:
                adm_by_year[d.year] += r["adm"]
                total += r["adm"]
        district_totals[district] = total
    grand = sum(district_totals.values())
    top_districts = sorted(district_totals.items(), key=lambda kv: -kv[1])[:5]

    # ---- lead-time correlation (district-day) ----
    lead = {}
    for lag in LAGS:
        xs, ys = [], []
        per_district = defaultdict(lambda: ([], []))
        by_year = defaultdict(lambda: ([], []))
        for (district, d), score in edsi.items():
            days = panels[district]
            outcome_days = [d + timedelta(days=lag + k) for k in range(7)]
            if any(od not in days or days[od]["adm"] is None for od in outcome_days):
                continue
            y = sum(days[od]["adm"] for od in outcome_days)
            xs.append(score)
            ys.append(y)
            per_district[district][0].append(score)
            per_district[district][1].append(y)
            by_year[d.year][0].append(score)
            by_year[d.year][1].append(y)
        district_rhos = [
            spearman(v[0], v[1])
            for v in per_district.values()
            if len(v[0]) > 100 and len(set(v[1])) > 5
        ]
        lead[str(lag)] = {
            "n_district_days": len(xs),
            "spearman_pooled": round(spearman(xs, ys), 4),
            "pearson_pooled": round(pearson(xs, ys), 4),
            "spearman_median_per_district": round(statistics.median(district_rhos), 4),
            "spearman_by_year": {
                str(y): round(spearman(v[0], v[1]), 4)
                for y, v in sorted(by_year.items())
                if len(v[0]) > 100
            },
        }

    # ---- tier calibration: EDSI tier at t vs admissions next 14 days ----
    tiers = ["LOW", "MODERATE", "HIGH", "CRITICAL"]
    def tier_of(s):
        return "CRITICAL" if s >= 75 else "HIGH" if s >= 55 else "MODERATE" if s >= 30 else "LOW"
    calib = {}
    for period, keep in (("full", lambda d: True), ("test_2025_2026", lambda d: d >= TEST_START)):
        buckets = defaultdict(list)
        for (district, d), score in edsi.items():
            if not keep(d):
                continue
            days = panels[district]
            outcome = [d + timedelta(days=k) for k in range(1, 15)]
            if any(od not in days or days[od]["adm"] is None for od in outcome):
                continue
            buckets[tier_of(score)].append(sum(days[od]["adm"] for od in outcome))
        calib[period] = {
            t: {
                "n": len(buckets[t]),
                "mean_admissions_next14d": round(statistics.fmean(buckets[t]), 2) if buckets[t] else None,
                "median_admissions_next14d": round(statistics.median(buckets[t]), 2) if buckets[t] else None,
            }
            for t in tiers
        }

    # ---- district-week outbreak classification (2-week lead) ----
    weekly_adm, weekly_edsi, weekly_rain = {}, {}, {}
    for district, days in panels.items():
        weeks = defaultdict(list)
        for d, r in days.items():
            weeks[week_key(d)].append((d, r))
        for wk, items in weeks.items():
            if len(items) == 7 and all(r["adm"] is not None for _d, r in items):
                weekly_adm[(district, wk)] = sum(r["adm"] for _d, r in items)
            scores = [edsi[(district, d)] for d, _r in items if (district, d) in edsi]
            if len(scores) == 7:
                weekly_edsi[(district, wk)] = statistics.fmean(scores)
            last_day = max(d for d, _r in items)
            if (district, last_day) in rain22:
                weekly_rain[(district, wk)] = rain22[(district, last_day)]

    thresholds = {}
    for district in districts:
        train_weeks = [
            v for (dist, wk), v in weekly_adm.items()
            if dist == district and TRAIN_YEARS[0] <= wk[0] <= TRAIN_YEARS[1]
        ]
        thresholds[district] = percentile(train_weeks, 0.75)

    def shift_week(wk, delta):
        monday = date.fromisocalendar(wk[0], wk[1], 1) + timedelta(weeks=delta)
        return week_key(monday)

    records = []  # one per district-week with all predictors present
    for (district, wk), adm in weekly_adm.items():
        if wk[0] < 2022:
            continue
        lead_wk = shift_week(wk, -2)
        prev_year_wk = (wk[0] - 1, wk[1])
        if (district, lead_wk) not in weekly_edsi:
            continue
        if (district, lead_wk) not in weekly_adm:
            continue
        records.append({
            "district": district,
            "week": wk,
            "monday": date.fromisocalendar(wk[0], wk[1], 1),
            "outbreak": 1 if adm > thresholds[district] else 0,
            "edsi": weekly_edsi[(district, lead_wk)],
            "persistence": weekly_adm[(district, lead_wk)],
            "seasonal_naive": weekly_adm.get((district, prev_year_wk)),
            "rain_only": weekly_rain.get((district, lead_wk)),
        })

    def classification(recs):
        labels = [r["outbreak"] for r in recs]
        out = {"n_district_weeks": len(recs), "outbreak_rate": round(statistics.fmean(labels), 4)}
        for name in ("edsi", "persistence", "seasonal_naive", "rain_only"):
            sub = [(r[name], r["outbreak"]) for r in recs if r[name] is not None]
            out[name] = {
                "n": len(sub),
                "roc_auc": round(auc([s for s, _ in sub], [y for _, y in sub]), 4),
                "pr_auc": round(average_precision([s for s, _ in sub], [y for _, y in sub]), 4),
            }
        # HIGH/CRITICAL alert rule on EDSI (mean of lead week >= 55)
        alerted = [r for r in recs if r["edsi"] >= 55]
        outbreaks = [r for r in recs if r["outbreak"] == 1]
        tp = sum(r["outbreak"] for r in alerted)
        out["edsi_high_critical_alert"] = {
            "alert_rate": round(len(alerted) / len(recs), 4),
            "precision": round(tp / len(alerted), 4) if alerted else None,
            "recall": round(tp / len(outbreaks), 4) if outbreaks else None,
        }
        # precision@top-10 districts per week, EDSI vs persistence ranking
        for name in ("edsi", "persistence"):
            by_week = defaultdict(list)
            for r in recs:
                by_week[r["week"]].append(r)
            hits, weeks = 0.0, 0
            for wk, rs in by_week.items():
                if len(rs) < 40:
                    continue
                top10 = sorted(rs, key=lambda r: -r[name])[:10]
                hits += sum(r["outbreak"] for r in top10) / 10.0
                weeks += 1
            out[f"precision_at_top10_{name}"] = {
                "weeks": weeks,
                "mean_precision": round(hits / weeks, 4) if weeks else None,
            }
        return out

    test_records = [r for r in records if r["monday"] >= TEST_START]
    train_records = [r for r in records if r["monday"] < TEST_START]

    results = {
        "generated_by": "validation/backtest_edsi.py",
        "dataset": {
            "name": "Daily District-Level Dengue Dataset of Bangladesh",
            "author": "Md Nakib Nasrullah",
            "source": "Kaggle: mdnakibnasrullah/dengue-dataset-of-bangladesh",
            "license": "CC BY-SA 4.0",
            "admissions_source": "DGHS reported hospital admissions",
            "weather_source": "Open-Meteo Historical Weather API, district-centre coordinates",
            "districts": len(districts),
            "date_range": [all_dates[0].isoformat(), all_dates[-1].isoformat()],
            "admissions_by_year": {str(y): int(v) for y, v in sorted(adm_by_year.items())},
            "missing_admission_district_days_by_year": {
                str(y): v for y, v in sorted(missing_by_year.items())
            },
            "dhaka_share_of_admissions": round(district_totals.get("Dhaka", 0) / grand, 4),
            "top5_districts_by_admissions": [
                {"district": d, "admissions": int(v), "share": round(v / grand, 4)}
                for d, v in top_districts
            ],
        },
        "method": {
            "edsi": "v1.0: production component curves, weights rain .4375/temp .3125/RH .25, rain sum t-21..t, tiers 30/55/75",
            "lead_outcome": "admissions summed over 7 days starting t+lag",
            "outbreak_week": "district-week admissions > district 75th percentile of weekly admissions (2022-2024)",
            "predictor_lead": "mean EDSI over week w-2 predicts outbreak in week w",
            "test_period": "2025-01-01..2026-12-01 (thresholds fixed on 2022-2024)",
        },
        "lead_time": lead,
        "tier_calibration": calib,
        "classification": {
            "train_2022_2024": classification(train_records),
            "test_2025_2026": classification(test_records),
            "full": classification(records),
        },
    }

    # Phase 2.5 recalibration: merge the train-only tuning record and
    # the single held-out comparison (validation/recalibrate_edsi.py).
    tuning_path = os.path.join(REPO, "validation", "tuning.json")
    recalib_path = os.path.join(REPO, "validation", "recalibration-results.json")
    for required in (tuning_path, recalib_path):
        if not os.path.exists(required):
            raise SystemExit(
                f"missing {required}: run validation/recalibrate_edsi.py "
                "--phase tune, then --phase final, first"
            )
    with open(tuning_path) as fh:
        tuning = json.load(fh)
    with open(recalib_path) as fh:
        recalib = json.load(fh)
    results["recalibration"] = {
        "protocol": tuning["protocol"],
        "candidates_evaluated": tuning["candidates_evaluated"],
        "guardrail": tuning["guardrail"],
        "top_candidates_by_train_auc": tuning["top_candidates_by_train_auc"][:5],
        "tier_quantile_targets": tuning["tier_selection"]["quantile_targets"],
        "analysis_only": tuning["analysis_only"],
        "train": {
            "old_v1_0": {
                "config": {k: tuning["old_v1_0"][k] for k in ("weights", "rain_lag_days", "tiers")},
                "classification": tuning["old_v1_0"]["train"],
                "calibration": tuning["old_v1_0"]["train_calibration"],
                "lead_spearman": tuning["old_v1_0"]["train_lead_spearman"],
            },
            "chosen_v1_1": {
                "config": tuning["chosen_v1_1_candidate"],
                "classification": tuning["chosen_train"],
                "calibration": tuning["tier_selection"]["train_calibration"],
                "lead_spearman": tuning["chosen_train_lead_spearman"],
            },
        },
        "test": {
            "old_v1_0": recalib["old_v1_0"],
            "chosen_v1_1": recalib["chosen_v1_1_candidate"],
        },
    }

    # Phase 2.6 recall-protecting recalibration: merge its train-only
    # tuning record and single frozen-config test comparison.
    tuning_recall_path = os.path.join(REPO, "validation", "tuning-recall.json")
    recalib_recall_path = os.path.join(
        REPO, "validation", "recalibration-recall-results.json")
    for required in (tuning_recall_path, recalib_recall_path):
        if not os.path.exists(required):
            raise SystemExit(
                f"missing {required}: run "
                "validation/recalibrate_recall_edsi.py --phase tune, "
                "then --phase final, first"
            )
    with open(tuning_recall_path) as fh:
        tuning_recall = json.load(fh)
    with open(recalib_recall_path) as fh:
        recalib_recall = json.load(fh)
    chosen_recall = tuning_recall["chosen_v1_2_candidate"]
    results["recalibration_recall"] = {
        "protocol": tuning_recall["protocol"],
        "level_used": tuning_recall["level_used"],
        "adopted": tuning_recall["adopted"],
        "guardrail": tuning_recall["guardrail"],
        "diagnostics": tuning_recall["diagnostics"],
        "train": {
            "v1_0": {
                "config": tuning_recall["reference_v1_0"]["config"],
                "classification": tuning_recall["reference_v1_0"]["train"],
                "calibration": tuning_recall["reference_v1_0"]["train_calibration"],
                "lead_spearman": tuning_recall["reference_v1_0"]["train_lead_spearman"],
            },
            "v1_1": {
                "config": tuning_recall["reference_v1_1"]["config"],
                "classification": tuning_recall["reference_v1_1"]["train"],
                "calibration": tuning_recall["reference_v1_1"]["train_calibration"],
                "lead_spearman": tuning_recall["reference_v1_1"]["train_lead_spearman"],
            },
            "chosen_v1_2": {
                "config": {k: chosen_recall[k]
                           for k in ("weights", "rain_lag_days", "tiers")},
                "classification": tuning_recall["chosen_train"],
                "calibration": chosen_recall["train_calibration"],
                "lead_spearman": tuning_recall["chosen_train_lead_spearman"],
            },
        },
        "test": {
            "v1_0": recalib_recall["old_v1_0"],
            "v1_1": recalib_recall["v1_1_calibrated"],
            "chosen_v1_2": recalib_recall["chosen_v1_2_candidate"],
        },
        "test_disclosure": recalib_recall["protocol"],
    }

    # Same aggregated results feed the public /validation page, so the
    # page can never drift from the reproducible backtest output.
    frontend_copy = os.path.join(
        REPO, "frontend", "src", "data", "validation-results.json"
    )
    os.makedirs(os.path.dirname(frontend_copy), exist_ok=True)
    for target in (args.out, frontend_copy):
        with open(target, "w") as fh:
            json.dump(results, fh, indent=2)
            fh.write("\n")

    print(f"districts={len(districts)} range={all_dates[0]}..{all_dates[-1]}")
    print(f"admissions_by_year={results['dataset']['admissions_by_year']}")
    for lag in LAGS:
        l = lead[str(lag)]
        print(f"lag={lag:2d}d spearman_pooled={l['spearman_pooled']} "
              f"median_per_district={l['spearman_median_per_district']} n={l['n_district_days']}")
    for period in ("train_2022_2024", "test_2025_2026"):
        c = results["classification"][period]
        print(f"{period}: n={c['n_district_weeks']} outbreak_rate={c['outbreak_rate']} "
              f"EDSI AUC={c['edsi']['roc_auc']} PR={c['edsi']['pr_auc']} | "
              f"persistence AUC={c['persistence']['roc_auc']} PR={c['persistence']['pr_auc']} | "
              f"seasonal AUC={c['seasonal_naive']['roc_auc']} | rain AUC={c['rain_only']['roc_auc']}")
        print(f"  alert>=55 precision={c['edsi_high_critical_alert']['precision']} "
              f"recall={c['edsi_high_critical_alert']['recall']} "
              f"P@top10 edsi={c['precision_at_top10_edsi']['mean_precision']} "
              f"persistence={c['precision_at_top10_persistence']['mean_precision']}")
    print("tier calibration (test):", json.dumps(calib["test_2025_2026"]))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
