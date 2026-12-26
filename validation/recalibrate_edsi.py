#!/usr/bin/env python3
"""Recalibrate EDSI weights/tiers on TRAIN data only (Phase 2.5).

PROTOCOL — declared in this file and committed BEFORE any tuning run.
Anti-leakage rules:
  * `--phase tune` uses ONLY outcome weeks/days before 2025-01-01
    (train 2022-2024; calibration outcomes must also end before
    2025-01-01). It writes validation/tuning.json with the chosen
    configuration. Held-out 2025-2026 data is never read for selection.
  * `--phase final` reads the frozen chosen config from tuning.json and
    evaluates old (v1.0) vs chosen (v1.1 candidate) on held-out
    2025-2026 exactly once for the publish decision. Whatever it shows
    is reported; there is no re-tuning against test results.

Search space (adoptable):
  * Component weights on the simplex, sixteenths grid: each of
    rain/temp/RH in {2/16 .. 12/16}, summing to 1.
  * Rain window lag L in {14, 21, 28} days (rain summed t-L..t
    inclusive, matching production's t-21..t convention; changing L is
    a Config.RAINFALL_LAG_DAYS change only, no DB schema change).
  * Component suitability curves unchanged (production curves).
  * Common support: a district-week enters selection only if every
    candidate window/aggregation has all 7 predictor days, so all
    candidates are compared on identical records.
Analysis-only (NOT adoptable here, would need ingestion logic changes):
  * 7-day-mean temperature/RH before the suitability curves.
  * Seasonal-baseline blend (rank-percentile mix with seasonal-naive
    admissions) — Phase 5 territory; EDSI stays purely environmental.

Selection objective (predeclared):
  * Primary: train outbreak-week ROC-AUC, outbreak = district-week
    admissions > district 75th percentile (2022-2024), predictor =
    mean EDSI over week w-2 (identical definition to Phase 2).
  * Tie-break: candidates within 0.002 AUC of the best are considered
    tied; among them pick the smallest distance to the original config
    (L1 weight distance + 0.125 if rain window != 21), then higher
    precision@top-10, then higher PR-AUC.
  * Adoption guardrail: new weights/window are adopted only if train
    AUC improves on v1.0 by >= 0.005; otherwise v1.0 weights/window
    are retained and only tiers are recalibrated.
  * Tiers: target thresholds are the 40th/70th/90th percentiles of
    train daily EDSI (chosen config), rounded to the nearest 5.
    Feasibility constraints on train: each tier >= 3% of calibration
    district-days, mean next-14d admissions strictly increasing across
    tiers, median non-decreasing, weekly HIGH+ alert rate within
    [0.15, 0.50]. Among feasible triples (step 5, gaps >= 10) pick the
    one closest to the quantile targets, then lower alert rate.
  * Secondary reported: PR-AUC, precision@top-10, alert
    precision/recall/rate, tier calibration, lead-time Spearman.

Run: .venv/bin/python validation/recalibrate_edsi.py --phase tune
     .venv/bin/python validation/recalibrate_edsi.py --phase final
"""

import argparse
import json
import os
import statistics
import sys
from collections import defaultdict
from datetime import date, timedelta

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "backend"))
sys.path.insert(0, os.path.join(REPO, "validation"))
from app.risk_engine import (  # noqa: E402
    humidity_suitability,
    rainfall_suitability,
    temperature_suitability,
)
from backtest_edsi import (  # noqa: E402
    DEFAULT_DATA,
    auc,
    average_precision,
    load_rows,
    percentile,
    ranks,
    spearman,
    week_key,
)

TEST_START = date(2025, 1, 1)
OLD = {
    "weights": {"rainfall": 0.4375, "temperature": 0.3125, "humidity": 0.25},
    "rain_lag_days": 21,
    "tiers": {"MODERATE": 30.0, "HIGH": 55.0, "CRITICAL": 75.0},
}
WINDOWS = (14, 21, 28)
TIER_NAMES = ("LOW", "MODERATE", "HIGH", "CRITICAL")


def build_components(panels):
    """Daily suitability components per district-day.

    Returns {(district, date): {rain14, rain21, rain28, temp, rh,
    temp7, rh7}} for days with a full 29-day history (common support).
    """
    comp = {}
    for district, days in panels.items():
        dates = sorted(days)
        if any((dates[i] - dates[0]).days != i for i in range(len(dates))):
            raise ValueError(f"{district}: panel dates not contiguous")
        rain = [days[d]["rain"] for d in dates]
        temp = [days[d]["temp"] for d in dates]
        rh = [days[d]["rh"] for d in dates]
        prefix = [0.0]
        for v in rain:
            prefix.append(prefix[-1] + v)
        for i, d in enumerate(dates):
            if i < 28:
                continue
            entry = {
                f"rain{lag}": rainfall_suitability(prefix[i + 1] - prefix[i - lag])
                for lag in WINDOWS
            }
            entry["temp"] = temperature_suitability(temp[i])
            entry["rh"] = humidity_suitability(rh[i])
            entry["temp7"] = temperature_suitability(statistics.fmean(temp[i - 6 : i + 1]))
            entry["rh7"] = humidity_suitability(statistics.fmean(rh[i - 6 : i + 1]))
            comp[(district, d)] = entry
    return comp


def score_of(entry, weights, lag, agg="latest"):
    t = entry["temp7"] if agg == "mean7" else entry["temp"]
    h = entry["rh7"] if agg == "mean7" else entry["rh"]
    return 100.0 * (
        weights["rainfall"] * entry[f"rain{lag}"]
        + weights["temperature"] * t
        + weights["humidity"] * h
    )


def weekly_records(panels, comp):
    """District-week outbreak records with weekly-mean components.

    Predictor week w-2 must have all 7 days of components (common
    support) and admissions (persistence); outcome week w admissions
    complete. Outbreak threshold: district 75th pct, 2022-2024.
    """
    weekly_adm, weekly_comp = {}, {}
    for district, days in panels.items():
        weeks = defaultdict(list)
        for d in days:
            weeks[week_key(d)].append(d)
        for wk, ds in weeks.items():
            if len(ds) == 7 and all(days[d]["adm"] is not None for d in ds):
                weekly_adm[(district, wk)] = sum(days[d]["adm"] for d in ds)
            if len(ds) == 7 and all((district, d) in comp for d in ds):
                weekly_comp[(district, wk)] = {
                    k: statistics.fmean(comp[(district, d)][k] for d in ds)
                    for k in comp[(district, ds[0])]
                }

    thresholds = {}
    for district in panels:
        train = [
            v for (dist, wk), v in weekly_adm.items()
            if dist == district and 2022 <= wk[0] <= 2024
        ]
        thresholds[district] = percentile(train, 0.75)

    def shift(wk, delta):
        monday = date.fromisocalendar(wk[0], wk[1], 1) + timedelta(weeks=delta)
        return week_key(monday)

    records = []
    for (district, wk), adm in weekly_adm.items():
        if wk[0] < 2022:
            continue
        lead_wk = shift(wk, -2)
        if (district, lead_wk) not in weekly_comp:
            continue
        if (district, lead_wk) not in weekly_adm:
            continue
        records.append({
            "district": district,
            "week": wk,
            "monday": date.fromisocalendar(wk[0], wk[1], 1),
            "outbreak": 1 if adm > thresholds[district] else 0,
            "comp": weekly_comp[(district, lead_wk)],
            "persistence": weekly_adm[(district, lead_wk)],
            "seasonal_naive": weekly_adm.get((district, (wk[0] - 1, wk[1]))),
        })
    return records


def record_scores(records, weights, lag, agg="latest"):
    return [score_of(r["comp"], weights, lag, agg) for r in records]


def precision_at_top10(records, scores):
    by_week = defaultdict(list)
    for r, s in zip(records, scores):
        by_week[r["week"]].append((s, r["outbreak"]))
    hits, weeks = 0.0, 0
    for items in by_week.values():
        if len(items) < 40:
            continue
        top = sorted(items, key=lambda x: -x[0])[:10]
        hits += sum(y for _s, y in top) / 10.0
        weeks += 1
    return round(hits / weeks, 4) if weeks else None


def classification_metrics(records, scores, high_threshold):
    labels = [r["outbreak"] for r in records]
    alerted = [(s, y) for s, y in zip(scores, labels) if s >= high_threshold]
    tp = sum(y for _s, y in alerted)
    return {
        "n_district_weeks": len(records),
        "outbreak_rate": round(statistics.fmean(labels), 4),
        "roc_auc": round(auc(scores, labels), 4),
        "pr_auc": round(average_precision(scores, labels), 4),
        "precision_at_top10": precision_at_top10(records, scores),
        "alert": {
            "threshold": high_threshold,
            "alert_rate": round(len(alerted) / len(records), 4),
            "precision": round(tp / len(alerted), 4) if alerted else None,
            "recall": round(tp / sum(labels), 4) if sum(labels) else None,
        },
    }


def tier_of(score, tiers):
    if score >= tiers["CRITICAL"]:
        return "CRITICAL"
    if score >= tiers["HIGH"]:
        return "HIGH"
    if score >= tiers["MODERATE"]:
        return "MODERATE"
    return "LOW"


def calibration(panels, comp, weights, lag, tiers, keep):
    """Daily tier vs admissions over next 14 days, for kept score dates."""
    buckets = defaultdict(list)
    for (district, d), entry in comp.items():
        if not keep(d):
            continue
        days = panels[district]
        outcome = [d + timedelta(days=k) for k in range(1, 15)]
        if any(od not in days or days[od]["adm"] is None for od in outcome):
            continue
        buckets[tier_of(score_of(entry, weights, lag), tiers)].append(
            sum(days[od]["adm"] for od in outcome)
        )
    total = sum(len(v) for v in buckets.values())
    return {
        t: {
            "n": len(buckets[t]),
            "share": round(len(buckets[t]) / total, 4) if total else None,
            "mean_admissions_next14d": round(statistics.fmean(buckets[t]), 2) if buckets[t] else None,
            "median_admissions_next14d": round(statistics.median(buckets[t]), 2) if buckets[t] else None,
        }
        for t in TIER_NAMES
    }


def lead_spearman(panels, comp, weights, lag, keep, lags=(14, 21, 28)):
    out = {}
    for lead in lags:
        xs, ys = [], []
        per_district = defaultdict(lambda: ([], []))
        for (district, d), entry in comp.items():
            if not keep(d):
                continue
            days = panels[district]
            outcome = [d + timedelta(days=lead + k) for k in range(7)]
            if any(od not in days or days[od]["adm"] is None for od in outcome):
                continue
            s = score_of(entry, weights, lag)
            y = sum(days[od]["adm"] for od in outcome)
            xs.append(s)
            ys.append(y)
            per_district[district][0].append(s)
            per_district[district][1].append(y)
        rhos = [
            spearman(v[0], v[1])
            for v in per_district.values()
            if len(v[0]) > 100 and len(set(v[1])) > 5
        ]
        out[str(lead)] = {
            "n_district_days": len(xs),
            "spearman_pooled": round(spearman(xs, ys), 4),
            "spearman_median_per_district": round(statistics.median(rhos), 4),
        }
    return out


def select_tiers(panels, comp, weights, lag, train_records):
    """Quantile-target tier thresholds under train feasibility rules."""
    daily = [
        score_of(entry, weights, lag)
        for (_dist, d), entry in comp.items()
        if date(2022, 1, 1) <= d and d + timedelta(days=14) < TEST_START
    ]
    targets = {
        "MODERATE": round(percentile(daily, 0.40) / 5) * 5,
        "HIGH": round(percentile(daily, 0.70) / 5) * 5,
        "CRITICAL": round(percentile(daily, 0.90) / 5) * 5,
    }
    weekly_scores = record_scores(train_records, weights, lag)
    best = None
    for mod in range(30, 70, 5):
        for high in range(mod + 10, 90, 5):
            alert_rate = statistics.fmean(s >= high for s in weekly_scores)
            if not 0.15 <= alert_rate <= 0.50:
                continue
            for crit in range(high + 10, 100, 5):
                tiers = {"MODERATE": float(mod), "HIGH": float(high), "CRITICAL": float(crit)}
                calib = calibration(
                    panels, comp, weights, lag, tiers,
                    lambda d: date(2022, 1, 1) <= d and d + timedelta(days=14) < TEST_START,
                )
                if any(calib[t]["share"] < 0.03 for t in TIER_NAMES):
                    continue
                means = [calib[t]["mean_admissions_next14d"] for t in TIER_NAMES]
                medians = [calib[t]["median_admissions_next14d"] for t in TIER_NAMES]
                if not all(means[i] < means[i + 1] for i in range(3)):
                    continue
                if not all(medians[i] <= medians[i + 1] for i in range(3)):
                    continue
                dist = sum(abs(tiers[k] - targets[k]) for k in targets)
                key = (dist, round(alert_rate, 4))
                if best is None or key < best[0]:
                    best = (key, tiers, calib, alert_rate)
    if best is None:
        raise RuntimeError("no feasible tier triple under protocol constraints")
    _key, tiers, calib, alert_rate = best
    return {
        "quantile_targets": targets,
        "chosen": tiers,
        "train_calibration": calib,
        "train_weekly_alert_rate": round(alert_rate, 4),
    }


def phase_tune(panels, comp, records):
    train = [r for r in records if r["monday"] < TEST_START]
    assert train and all(r["monday"] < TEST_START for r in train)
    labels = [r["outbreak"] for r in train]

    candidates = []
    for lag in WINDOWS:
        for rain16 in range(2, 13):
            for temp16 in range(2, 13):
                rh16 = 16 - rain16 - temp16
                if not 2 <= rh16 <= 12:
                    continue
                weights = {
                    "rainfall": rain16 / 16,
                    "temperature": temp16 / 16,
                    "humidity": rh16 / 16,
                }
                scores = record_scores(train, weights, lag)
                candidates.append({
                    "weights": weights,
                    "rain_lag_days": lag,
                    "train_roc_auc": round(auc(scores, labels), 4),
                })
    candidates.sort(key=lambda c: -c["train_roc_auc"])
    best_auc = candidates[0]["train_roc_auc"]

    old_scores = record_scores(train, OLD["weights"], OLD["rain_lag_days"])
    old_auc = round(auc(old_scores, labels), 4)

    eligible = [c for c in candidates if c["train_roc_auc"] >= best_auc - 0.002]
    for c in eligible:
        scores = record_scores(train, c["weights"], c["rain_lag_days"])
        c["train_pr_auc"] = round(average_precision(scores, labels), 4)
        c["train_precision_at_top10"] = precision_at_top10(train, scores)
        c["distance_to_original"] = round(
            sum(abs(c["weights"][k] - OLD["weights"][k]) for k in OLD["weights"])
            + (0.0 if c["rain_lag_days"] == 21 else 0.125),
            4,
        )
    eligible.sort(key=lambda c: (
        c["distance_to_original"],
        -(c["train_precision_at_top10"] or 0),
        -c["train_pr_auc"],
    ))
    picked = eligible[0]

    adopted_weights = picked["weights"]
    adopted_lag = picked["rain_lag_days"]
    guardrail_note = "new weights/window adopted (train AUC gain >= 0.005)"
    if picked["train_roc_auc"] - old_auc < 0.005:
        adopted_weights, adopted_lag = OLD["weights"], OLD["rain_lag_days"]
        guardrail_note = (
            "train AUC gain < 0.005: v1.0 weights/window retained, "
            "tiers recalibrated only"
        )

    tier_sel = select_tiers(panels, comp, adopted_weights, adopted_lag, train)
    chosen = {
        "weights": adopted_weights,
        "rain_lag_days": adopted_lag,
        "tiers": tier_sel["chosen"],
    }

    # Analysis-only: 7-day-mean temp/RH with v1.0 weights (not adoptable).
    agg_scores = record_scores(train, OLD["weights"], 21, agg="mean7")
    # Analysis-only: seasonal rank blend on the subset with seasonal data.
    subset = [r for r in train if r["seasonal_naive"] is not None]
    sub_labels = [r["outbreak"] for r in subset]
    edsi_pct = [r / len(subset) for r in ranks(record_scores(subset, OLD["weights"], 21))]
    seas_pct = [r / len(subset) for r in ranks([r["seasonal_naive"] for r in subset])]
    blends = {}
    for alpha in (0.25, 0.5, 0.75):
        blended = [alpha * e + (1 - alpha) * s for e, s in zip(edsi_pct, seas_pct)]
        blends[str(alpha)] = round(auc(blended, sub_labels), 4)

    tuning = {
        "protocol": "train 2022-2024 only; see recalibrate_edsi.py docstring",
        "train_records": len(train),
        "candidates_evaluated": len(candidates),
        "old_v1_0": {
            **OLD,
            "train": classification_metrics(train, old_scores, OLD["tiers"]["HIGH"]),
            "train_calibration": calibration(
                panels, comp, OLD["weights"], OLD["rain_lag_days"], OLD["tiers"],
                lambda d: date(2022, 1, 1) <= d and d + timedelta(days=14) < TEST_START,
            ),
            "train_lead_spearman": lead_spearman(
                panels, comp, OLD["weights"], OLD["rain_lag_days"],
                lambda d: date(2022, 1, 1) <= d and d + timedelta(days=35) < TEST_START,
            ),
        },
        "top_candidates_by_train_auc": candidates[:10],
        "eligible_within_0_002": eligible,
        "picked_by_tiebreak": picked,
        "guardrail": guardrail_note,
        "chosen_v1_1_candidate": chosen,
        "tier_selection": tier_sel,
        "chosen_train": classification_metrics(
            train,
            record_scores(train, adopted_weights, adopted_lag),
            chosen["tiers"]["HIGH"],
        ),
        "chosen_train_lead_spearman": lead_spearman(
            panels, comp, adopted_weights, adopted_lag,
            lambda d: date(2022, 1, 1) <= d and d + timedelta(days=35) < TEST_START,
        ),
        "analysis_only": {
            "mean7_temp_rh_old_weights_train_auc": round(auc(agg_scores, labels), 4),
            "seasonal_blend_subset_n": len(subset),
            "seasonal_blend_edsi_only_auc_same_subset": round(
                auc(record_scores(subset, OLD["weights"], 21), sub_labels), 4
            ),
            "seasonal_blend_auc_by_edsi_weight": blends,
        },
    }
    out = os.path.join(REPO, "validation", "tuning.json")
    with open(out, "w") as fh:
        json.dump(tuning, fh, indent=2)
        fh.write("\n")
    print(f"train n={len(train)} candidates={len(candidates)}")
    print(f"old v1.0 train AUC={old_auc} PR={tuning['old_v1_0']['train']['pr_auc']} "
          f"P@10={tuning['old_v1_0']['train']['precision_at_top10']} "
          f"alert={tuning['old_v1_0']['train']['alert']}")
    for c in candidates[:5]:
        print(f"  cand lag={c['rain_lag_days']} w={c['weights']} AUC={c['train_roc_auc']}")
    print(f"picked={picked}")
    print(f"guardrail: {guardrail_note}")
    print(f"chosen={chosen}")
    print(f"tier targets={tier_sel['quantile_targets']} alert_rate={tier_sel['train_weekly_alert_rate']}")
    print(f"chosen train={tuning['chosen_train']}")
    print(f"analysis_only={tuning['analysis_only']}")
    print(f"wrote {out}")


def phase_final(panels, comp, records):
    with open(os.path.join(REPO, "validation", "tuning.json")) as fh:
        tuning = json.load(fh)
    chosen = tuning["chosen_v1_1_candidate"]
    test = [r for r in records if r["monday"] >= TEST_START]
    assert test and all(r["monday"] >= TEST_START for r in test)

    def block(cfg):
        scores = record_scores(test, cfg["weights"], cfg["rain_lag_days"])
        return {
            "config": cfg,
            "test": classification_metrics(test, scores, cfg["tiers"]["HIGH"]),
            "test_calibration": calibration(
                panels, comp, cfg["weights"], cfg["rain_lag_days"], cfg["tiers"],
                lambda d: d >= TEST_START,
            ),
            "test_lead_spearman": lead_spearman(
                panels, comp, cfg["weights"], cfg["rain_lag_days"],
                lambda d: d >= TEST_START,
            ),
        }

    result = {
        "protocol": "chosen config frozen from tuning.json (train-only); "
                    "this held-out 2025-2026 comparison run once",
        "old_v1_0": block(OLD),
        "chosen_v1_1_candidate": block(chosen),
        "train_reference": {
            "old": tuning["old_v1_0"]["train"],
            "chosen": tuning["chosen_train"],
        },
    }
    out = os.path.join(REPO, "validation", "recalibration-results.json")
    with open(out, "w") as fh:
        json.dump(result, fh, indent=2)
        fh.write("\n")
    for name in ("old_v1_0", "chosen_v1_1_candidate"):
        b = result[name]
        print(f"{name}: test AUC={b['test']['roc_auc']} PR={b['test']['pr_auc']} "
              f"P@10={b['test']['precision_at_top10']} alert={b['test']['alert']} "
              f"n={b['test']['n_district_weeks']}")
        print(f"  calibration={json.dumps(b['test_calibration'])}")
        print(f"  lead={json.dumps(b['test_lead_spearman'])}")
    print(f"wrote {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=("tune", "final"), required=True)
    ap.add_argument("--data", default=DEFAULT_DATA)
    args = ap.parse_args()
    panels = load_rows(args.data)
    comp = build_components(panels)
    records = weekly_records(panels, comp)
    if args.phase == "tune":
        phase_tune(panels, comp, records)
    else:
        phase_final(panels, comp, records)


if __name__ == "__main__":
    main()
