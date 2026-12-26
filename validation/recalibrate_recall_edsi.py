#!/usr/bin/env python3
"""Recall-protecting EDSI recalibration (Phase 2.6), train-only selection.

PROTOCOL — declared in this file and committed BEFORE any selection run
(2026-12-26, Maruf's choice after the v1.1 tradeoff was reported).

Why: v1.1-calibrated (selected train-only in Phase 2.5) sharpened alerts
but its single held-out evaluation showed alert recall falling
0.845 -> 0.642. For an early-warning product, missing outbreaks is the
costly error; Maruf asked for a protocol that protects recall. The
rationale and every number below come from TRAIN (2022-2024) figures
already published in validation/tuning.json plus that product reasoning
— not from searching the test set.

HONESTY DISCLOSURE: the 2025-2026 test period has already been
inspected once (the Phase 2.5 v1.0-vs-v1.1 comparison that motivated
this protocol). It is therefore no longer a pristine held-out set for
choosing BETWEEN protocols. Mitigations, binding here:
  * Selection below uses 2022-2024 train data ONLY (`--phase tune`
    never reads outcome weeks/days from 2025+).
  * The frozen chosen config is evaluated on 2025-2026 exactly once
    (`--phase final`), whatever it shows. No re-tuning afterwards;
    if the recall target is missed on test, that is reported and
    v1.0/v1.1/v1.2 are presented to Maruf as options.
  * The /validation page and README disclose the prior test inspection.
    Clean future proof is prospective scoring (Phase 5), not this set.

Definitions (identical to Phase 2/2.5, kept consistent):
  * Outbreak week: district-week admissions > district 75th percentile
    of weekly admissions (2022-2024). Predictor: mean EDSI over week
    w-2 (common-support records, production suitability curves).
  * ALERT = predictor >= HIGH tier threshold (production alerting keys
    off HIGH/CRITICAL labels). Alert rate/precision/recall are weekly.
  * Tier calibration: daily tier at t vs admissions over next 14 days.

Predeclared objective and constraints (train):
  * Maximize train outbreak-week ROC-AUC subject to BOTH
      train alert recall >= 0.80   (v1.0 train recall 0.8484: protect
                                    most of it; v1.1 train recall was
                                    0.7535, below this floor)
      train weekly alert rate <= 0.55 (v1.0 train 0.605: still a real
                                    reduction in alert volume)
  * Relaxation order if infeasible (report the level actually used):
      L1 recall >= 0.80 and alert rate <= 0.55
      L2 recall >= 0.80 and alert rate <= 0.60
      L3 recall >= 0.75 and alert rate <= 0.55
      L4 recall >= 0.75 and alert rate <= 0.60
    If no level yields a tier-feasible config, nothing is adopted and
    train diagnostics (best recall at alert <= 0.55 etc.) are reported.
  * Adoption guardrail: chosen train AUC must be >= v1.0 train AUC
    (0.7412) — recall protection must not cost discrimination versus
    the original. If the guardrail fails, the frozen candidate is
    still evaluated once on test for Maruf's decision, but production
    code is NOT changed.
  * Secondary reported: PR-AUC, precision@top-10, alert precision,
    tier calibration, CRITICAL share, lead-time Spearman.

Search space (adoptable, same as Phase 2.5 plus tier search):
  * Weights: sixteenths simplex, each of rain/temp/RH in {2/16..12/16}.
  * Rain window lag in {14, 21, 28} days (config-only change).
  * HIGH threshold in {40, 45, ..., 85}; MODERATE in {25..HIGH-10}
    and CRITICAL in {HIGH+10..95}, all step 5, gaps >= 10.
  * Tier feasibility on train: each tier >= 3% of calibration
    district-days, mean next-14d admissions strictly increasing across
    LOW<MODERATE<HIGH<CRITICAL, median non-decreasing.

Selection procedure (deterministic):
  1. Enumerate all 198 weight/window candidates; for each HIGH
     threshold compute train alert rate/recall/precision.
  2. At the strictest feasible relaxation level, take (candidate,
     HIGH) pairs meeting the level; best AUC among them defines a
     tie window (within 0.002 AUC). Rank tie-window pairs by higher
     train recall, then closest to the v1.1 config (L1 weight
     distance + 0.125 if lag != 28 + |HIGH-85|/200), then higher
     alert precision.
  3. In that ranked order, search MODERATE/CRITICAL triples; the
     first pair with a tier-feasible triple wins. Its triple is the
     feasible one closest to the train daily-EDSI 40th/90th
     percentile targets (rounded to 5), then higher CRITICAL, then
     lower MODERATE. If no tie-window pair is tier-feasible, expand
     to all pairs at the level ranked by AUC desc, recall desc,
     distance to v1.1; if still none, drop to the next level.

Version naming if adopted: v1.2-recall-calibrated. v1.1 was never
deployed; version history documents all three honestly.

Run: .venv/bin/python validation/recalibrate_recall_edsi.py --phase tune
     .venv/bin/python validation/recalibrate_recall_edsi.py --phase final
"""

import argparse
import bisect
import json
import os
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "backend"))
sys.path.insert(0, os.path.join(REPO, "validation"))
from backtest_edsi import DEFAULT_DATA, auc, load_rows, percentile  # noqa: E402
from recalibrate_edsi import (  # noqa: E402
    TEST_START,
    TIER_NAMES,
    WINDOWS,
    build_components,
    calibration,
    classification_metrics,
    lead_spearman,
    record_scores,
    score_of,
    weekly_records,
)

V1_0 = {
    "weights": {"rainfall": 0.4375, "temperature": 0.3125, "humidity": 0.25},
    "rain_lag_days": 21,
    "tiers": {"MODERATE": 30.0, "HIGH": 55.0, "CRITICAL": 75.0},
}
V1_1 = {
    "weights": {"rainfall": 0.50, "temperature": 0.25, "humidity": 0.25},
    "rain_lag_days": 28,
    "tiers": {"MODERATE": 60.0, "HIGH": 85.0, "CRITICAL": 95.0},
}
LEVELS = [
    {"level": "L1", "min_recall": 0.80, "max_alert_rate": 0.55},
    {"level": "L2", "min_recall": 0.80, "max_alert_rate": 0.60},
    {"level": "L3", "min_recall": 0.75, "max_alert_rate": 0.55},
    {"level": "L4", "min_recall": 0.75, "max_alert_rate": 0.60},
]
HIGH_GRID = list(range(40, 90, 5))
TRAIN_DAILY_START = date(2022, 1, 1)


def distance_to_v1_1(weights, lag, high):
    return round(
        sum(abs(weights[k] - V1_1["weights"][k]) for k in weights)
        + (0.0 if lag == V1_1["rain_lag_days"] else 0.125)
        + abs(high - V1_1["tiers"]["HIGH"]) / 200.0,
        4,
    )


def alert_stats(scores, labels, high):
    alerted = [(s, y) for s, y in zip(scores, labels) if s >= high]
    tp = sum(y for _s, y in alerted)
    return {
        "alert_rate": len(alerted) / len(scores),
        "precision": tp / len(alerted) if alerted else None,
        "recall": tp / sum(labels) if sum(labels) else None,
    }


def train_daily(panels, comp):
    """(component entry, next-14d admissions) for train calibration days."""
    out = []
    for (district, d), entry in comp.items():
        if d < TRAIN_DAILY_START or d + timedelta(days=14) >= TEST_START:
            continue
        days = panels[district]
        outcome = [d + timedelta(days=k) for k in range(1, 15)]
        if any(od not in days or days[od]["adm"] is None for od in outcome):
            continue
        out.append((entry, sum(days[od]["adm"] for od in outcome)))
    return out


class DailyBins:
    """Exact tier calibration via 5-point score bins (thresholds are
    multiples of 5, so bins align with tier boundaries)."""

    def __init__(self, daily, weights, lag):
        self.scores = [score_of(e, weights, lag) for e, _y in daily]
        self.bins = [None] * 21  # bin i = scores in [5i, 5i+5); bin 20 = >=100
        for i in range(21):
            self.bins[i] = {"n": 0, "sum": 0.0, "hist": Counter()}
        for s, (_e, y) in zip(self.scores, daily):
            b = self.bins[min(int(s // 5), 20)]
            b["n"] += 1
            b["sum"] += y
            b["hist"][y] += 1
        self.total = len(daily)
        self.targets = {
            "MODERATE": round(percentile(self.scores, 0.40) / 5) * 5,
            "CRITICAL": round(percentile(self.scores, 0.90) / 5) * 5,
        }

    def _slice_stats(self, lo_bin, hi_bin):
        n, total, hist = 0, 0.0, Counter()
        for i in range(lo_bin, hi_bin):
            b = self.bins[i]
            n += b["n"]
            total += b["sum"]
            hist.update(b["hist"])
        if not n:
            return {"n": 0, "share": 0.0, "mean": None, "median": None}
        # exact median from the outcome histogram
        def kth(k):  # 0-based order statistic
            seen = 0
            for v in sorted(hist):
                seen += hist[v]
                if seen > k:
                    return v
            raise AssertionError
        median = kth(n // 2) if n % 2 else (kth(n // 2 - 1) + kth(n // 2)) / 2
        return {
            "n": n,
            "share": n / self.total,
            "mean": total / n,
            "median": median,
        }

    def calibration_for(self, tiers):
        edges = [0, int(tiers["MODERATE"] // 5), int(tiers["HIGH"] // 5),
                 int(tiers["CRITICAL"] // 5), 21]
        return {
            t: self._slice_stats(edges[i], edges[i + 1])
            for i, t in enumerate(TIER_NAMES)
        }

    def feasible_triple(self, high):
        best = None
        for mod in range(25, high - 5, 5):
            for crit in range(high + 10, 100, 5):
                tiers = {"MODERATE": float(mod), "HIGH": float(high),
                         "CRITICAL": float(crit)}
                calib = self.calibration_for(tiers)
                if any(calib[t]["share"] < 0.03 for t in TIER_NAMES):
                    continue
                means = [calib[t]["mean"] for t in TIER_NAMES]
                medians = [calib[t]["median"] for t in TIER_NAMES]
                if not all(means[i] < means[i + 1] for i in range(3)):
                    continue
                if not all(medians[i] <= medians[i + 1] for i in range(3)):
                    continue
                dist = (abs(mod - self.targets["MODERATE"])
                        + abs(crit - self.targets["CRITICAL"]))
                key = (dist, -crit, mod)
                if best is None or key < best[0]:
                    best = (key, tiers, calib)
        return best  # (key, tiers, calib) or None


def fmt_calib(calib):
    return {
        t: {
            "n": calib[t]["n"],
            "share": round(calib[t]["share"], 4),
            "mean_admissions_next14d": round(calib[t]["mean"], 2),
            "median_admissions_next14d": round(calib[t]["median"], 2),
        }
        for t in TIER_NAMES
    }


def phase_tune(panels, comp, records):
    train = [r for r in records if r["monday"] < TEST_START]
    assert train and all(r["monday"] < TEST_START for r in train)
    labels = [r["outbreak"] for r in train]
    daily = train_daily(panels, comp)

    def reference(cfg):
        scores = record_scores(train, cfg["weights"], cfg["rain_lag_days"])
        return {
            "config": cfg,
            "train": classification_metrics(train, scores, cfg["tiers"]["HIGH"]),
            "train_calibration": calibration(
                panels, comp, cfg["weights"], cfg["rain_lag_days"], cfg["tiers"],
                lambda d: TRAIN_DAILY_START <= d and d + timedelta(days=14) < TEST_START,
            ),
            "train_lead_spearman": lead_spearman(
                panels, comp, cfg["weights"], cfg["rain_lag_days"],
                lambda d: TRAIN_DAILY_START <= d and d + timedelta(days=35) < TEST_START,
            ),
        }

    ref_v1_0 = reference(V1_0)
    ref_v1_1 = reference(V1_1)
    v1_0_auc = ref_v1_0["train"]["roc_auc"]

    pairs = []
    candidates = 0
    for lag in WINDOWS:
        for rain16 in range(2, 13):
            for temp16 in range(2, 13):
                rh16 = 16 - rain16 - temp16
                if not 2 <= rh16 <= 12:
                    continue
                candidates += 1
                weights = {"rainfall": rain16 / 16,
                           "temperature": temp16 / 16,
                           "humidity": rh16 / 16}
                scores = record_scores(train, weights, lag)
                cand_auc = auc(scores, labels)
                for high in HIGH_GRID:
                    stats = alert_stats(scores, labels, high)
                    pairs.append({
                        "weights": weights,
                        "rain_lag_days": lag,
                        "high": float(high),
                        "train_roc_auc": round(cand_auc, 4),
                        "alert_rate": round(stats["alert_rate"], 4),
                        "recall": round(stats["recall"], 4),
                        "precision": round(stats["precision"], 4)
                        if stats["precision"] is not None else None,
                        "distance_to_v1_1": distance_to_v1_1(weights, lag, high),
                    })

    # Train diagnostics (reported whatever happens).
    at_alert_55 = [p for p in pairs if p["alert_rate"] <= 0.55]
    diagnostics = {
        "max_train_recall_at_alert_rate_le_0_55": max(
            at_alert_55, key=lambda p: (p["recall"], p["train_roc_auc"])),
        "max_train_recall_at_alert_rate_le_0_60": max(
            (p for p in pairs if p["alert_rate"] <= 0.60),
            key=lambda p: (p["recall"], p["train_roc_auc"])),
        "min_train_alert_rate_at_recall_ge_0_80": min(
            (p for p in pairs if p["recall"] >= 0.80),
            key=lambda p: (p["alert_rate"], -p["train_roc_auc"]), default=None),
    }

    bins_cache = {}

    def bins_for(pair):
        key = (tuple(pair["weights"].values()), pair["rain_lag_days"])
        if key not in bins_cache:
            bins_cache[key] = DailyBins(daily, pair["weights"],
                                        pair["rain_lag_days"])
        return bins_cache[key]

    chosen = None
    level_used = None
    tier_attempts = 0
    for level in LEVELS:
        feasible = [p for p in pairs
                    if p["recall"] >= level["min_recall"]
                    and p["alert_rate"] <= level["max_alert_rate"]]
        if not feasible:
            continue
        best_auc = max(p["train_roc_auc"] for p in feasible)
        tie = [p for p in feasible if p["train_roc_auc"] >= best_auc - 0.002]
        tie.sort(key=lambda p: (-p["recall"], p["distance_to_v1_1"],
                                -(p["precision"] or 0)))
        rest = [p for p in feasible if p not in tie]
        rest.sort(key=lambda p: (-p["train_roc_auc"], -p["recall"],
                                 p["distance_to_v1_1"]))
        for pair in tie + rest:
            tier_attempts += 1
            found = bins_for(pair).feasible_triple(int(pair["high"]))
            if found is None:
                continue
            _key, tiers, calib = found
            chosen = {
                "weights": pair["weights"],
                "rain_lag_days": pair["rain_lag_days"],
                "tiers": tiers,
                "selection_pair": pair,
                "tier_quantile_targets": bins_for(pair).targets,
                "train_calibration": fmt_calib(calib),
            }
            level_used = level
            break
        if chosen:
            break

    adopted = bool(chosen) and chosen["selection_pair"]["train_roc_auc"] >= v1_0_auc
    guardrail = (
        "adopted: train-feasible and train AUC >= v1.0 train AUC"
        if adopted else
        "NOT adopted: no tier-feasible config at any level"
        if not chosen else
        "NOT adopted: chosen train AUC below v1.0 train AUC guardrail; "
        "frozen candidate still evaluated once on test for Maruf"
    )

    tuning = {
        "protocol": "recall-protecting, train 2022-2024 selection only; "
                    "see recalibrate_recall_edsi.py docstring (committed "
                    "before selection). Test 2025-2026 was previously "
                    "inspected once for the v1.1 tradeoff decision.",
        "train_records": len(train),
        "candidates_evaluated": candidates,
        "levels": LEVELS,
        "level_used": level_used,
        "diagnostics": diagnostics,
        "reference_v1_0": ref_v1_0,
        "reference_v1_1": ref_v1_1,
        "chosen_v1_2_candidate": chosen,
        "tier_feasibility_attempts": tier_attempts,
        "adopted": adopted,
        "guardrail": guardrail,
    }
    if chosen:
        cfg = {k: chosen[k] for k in ("weights", "rain_lag_days", "tiers")}
        tuning["chosen_train"] = classification_metrics(
            train, record_scores(train, cfg["weights"], cfg["rain_lag_days"]),
            cfg["tiers"]["HIGH"])
        tuning["chosen_train_lead_spearman"] = lead_spearman(
            panels, comp, cfg["weights"], cfg["rain_lag_days"],
            lambda d: TRAIN_DAILY_START <= d and d + timedelta(days=35) < TEST_START)
    out = os.path.join(REPO, "validation", "tuning-recall.json")
    with open(out, "w") as fh:
        json.dump(tuning, fh, indent=2)
        fh.write("\n")

    for name, ref in (("v1.0", ref_v1_0), ("v1.1", ref_v1_1)):
        t = ref["train"]
        print(f"{name} train AUC={t['roc_auc']} PR={t['pr_auc']} "
              f"P@10={t['precision_at_top10']} alert={t['alert']}")
    print(f"train n={len(train)} candidates={candidates} pairs={len(pairs)}")
    print(f"diagnostics={json.dumps(diagnostics)}")
    print(f"level_used={level_used} tier_attempts={tier_attempts}")
    if chosen:
        print(f"chosen={ {k: chosen[k] for k in ('weights','rain_lag_days','tiers')} }")
        print(f"selection_pair={chosen['selection_pair']}")
        print(f"chosen train={tuning['chosen_train']}")
        print(f"train calibration={json.dumps(chosen['train_calibration'])}")
    print(f"adopted={adopted} guardrail: {guardrail}")
    print(f"wrote {out}")


def phase_final(panels, comp, records):
    with open(os.path.join(REPO, "validation", "tuning-recall.json")) as fh:
        tuning = json.load(fh)
    chosen = tuning["chosen_v1_2_candidate"]
    if not chosen:
        raise SystemExit("no frozen v1.2 candidate in tuning-recall.json")
    cfg_v1_2 = {k: chosen[k] for k in ("weights", "rain_lag_days", "tiers")}
    test = [r for r in records if r["monday"] >= TEST_START]
    assert test and all(r["monday"] >= TEST_START for r in test)

    def block(cfg):
        scores = record_scores(test, cfg["weights"], cfg["rain_lag_days"])
        return {
            "config": cfg,
            "test": classification_metrics(test, scores, cfg["tiers"]["HIGH"]),
            "test_calibration": calibration(
                panels, comp, cfg["weights"], cfg["rain_lag_days"], cfg["tiers"],
                lambda d: d >= TEST_START),
            "test_lead_spearman": lead_spearman(
                panels, comp, cfg["weights"], cfg["rain_lag_days"],
                lambda d: d >= TEST_START),
        }

    result = {
        "protocol": "v1.2 config frozen from tuning-recall.json "
                    "(train-only selection); this 2025-2026 evaluation "
                    "run once. Disclosure: test period was previously "
                    "inspected once for the v1.1 tradeoff decision, so "
                    "it is not pristine for protocol choice; prospective "
                    "scoring is the clean future proof.",
        "level_used": tuning["level_used"],
        "adopted": tuning["adopted"],
        "old_v1_0": block(V1_0),
        "v1_1_calibrated": block(V1_1),
        "chosen_v1_2_candidate": block(cfg_v1_2),
        "train_reference": {
            "v1_0": tuning["reference_v1_0"]["train"],
            "v1_1": tuning["reference_v1_1"]["train"],
            "v1_2": tuning["chosen_train"],
        },
    }
    out = os.path.join(REPO, "validation", "recalibration-recall-results.json")
    with open(out, "w") as fh:
        json.dump(result, fh, indent=2)
        fh.write("\n")
    for name in ("old_v1_0", "v1_1_calibrated", "chosen_v1_2_candidate"):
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
