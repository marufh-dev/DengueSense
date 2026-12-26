# DengueSense Validation Lab (Phase 2)

Backtest of the production EDSI environmental-suitability score against
DGHS-reported district hospital admissions. Results are published as measured,
including where EDSI loses to simple baselines.

## Dataset

- **Used:** "Daily District-Level Dengue Dataset of Bangladesh" by
  Md Nakib Nasrullah (Kaggle:
  `mdnakibnasrullah/dengue-dataset-of-bangladesh`), **CC BY-SA 4.0**.
  Daily admissions for 64 districts, 2021-12-13 to 2026-12-01; admissions
  sourced from DGHS, weather from the Open-Meteo Historical Weather API at
  district-centre coordinates, population density from Census 2022.
  Downloaded 2026-12-26 via Kaggle's public dataset-download endpoint
  (no login). Raw data is **not** committed to this repo; only this code,
  the aggregated `results.json`, and citations are. Derived aggregates are
  shared under the same CC BY-SA 4.0 terms with attribution.
- **Also assessed:** Mendeley Data DOI 10.17632/xmkrm5mpjt.1
  ("Daily District-Level Dengue Hospitalisations, Deaths and ERA5 Weather in
  Bangladesh, 2022–2026", Saha & Prachi), **CC BY 4.0**, DGHS reports
  recovered from the Internet Archive + DGHS website, ERA5 weather via
  Open-Meteo. Metadata/provenance verified via the Mendeley public API, but
  file download was blocked by a Cloudflare bot check from this environment
  (HTTP 403), so it was not used. It remains the preferred cross-check source
  if downloaded through a browser later.

### Provenance cross-check (2026-12-26)

Dataset annual admission sums vs published DGHS annual totals:

| Year | Dataset sum | DGHS official | Difference |
|---|---|---|---|
| 2022 | 62,119 | 62,382 | −0.42% |
| 2023 | 316,354 | 321,179 | −1.50% |
| 2024 | 99,635 | 101,214 | −1.56% |
| 2025 | 101,577 | 102,861 | −1.25% |

Consistent small undercount, compatible with missing district-days.
2026 in the dataset ends 2026-12-01 with 448 missing admission
district-days (7 peak-season days in Aug–Sep 2026); missing values are
excluded from every metric, never zero-filled.

## Method (fixed before results)

- `EDSI(t)` imports the production
  `backend/app/risk_engine.calculate_environmental_score` and feeds it
  temperature(t), relative humidity(t), and rainfall summed over
  t−21..t inclusive (22 days), exactly as `backend/app/ingestion.py`
  computes it in production. Full window required.
- Lead-time outcome: admissions summed over the 7 days starting at
  t+lag for lag ∈ {0, 7, 14, 21, 28} days; all 7 outcome days must be
  present, so weather ends before the outcome window.
- Outbreak week: ISO district-week admissions above that district's own
  75th percentile of weekly admissions, with the percentile computed on
  **2022–2024 only**. Headline classification metrics use the held-out
  **2025–2026** test period. Predictor is mean EDSI over week w−2
  (two-week lead).
- Baselines at the same lead: persistence (admissions in week w−2),
  seasonal-naive (same ISO week, previous year), rain-only (22-day
  rainfall sum at end of week w−2).

## Reproduce

```bash
# 1. Download the Kaggle dataset zip (CC BY-SA 4.0) to
#    ~/workspace/denguesense-validation-data/kaggle-dengue.zip
#    (or pass --data <zip-or-csv-dir>)
# 2. Recalibration (train selection, then one held-out comparison):
.venv/bin/python validation/recalibrate_edsi.py --phase tune
.venv/bin/python validation/recalibrate_edsi.py --phase final
# 2b. Recall-protecting recalibration (Phase 2.6, same discipline):
.venv/bin/python validation/recalibrate_recall_edsi.py --phase tune
.venv/bin/python validation/recalibrate_recall_edsi.py --phase final
# 3. Backtest + merge recalibration into results (also writes the
#    frontend copy the /validation page reads):
.venv/bin/python validation/backtest_edsi.py
```

Pure standard library apart from the production scoring import; runtime
≈13 s. Re-running from a clean checkout reproduces `results.json`
byte-for-byte given the same dataset version.

## Recalibration protocol (Phase 2.5, declared before tuning)

Maruf chose "recalibrate first, publish after" on 2026-12-26. The full
protocol is in `validation/recalibrate_edsi.py`'s docstring, committed
before any tuning run:

- Tune **only** on train 2022–2024 (`--phase tune`); held-out
  2025–2026 is evaluated **once** at the end (`--phase final`) with the
  frozen chosen config. No re-tuning against test results.
- Adoptable search space: component weights on a sixteenths simplex
  grid (each 2/16–12/16), rain-window lag 14/21/28 days (config-only
  change, no DB schema change), production suitability curves
  unchanged, common-support records for every candidate.
- Primary objective: train outbreak-week ROC-AUC (same outbreak
  definition and 2-week lead as above). Candidates within 0.002 AUC of
  the best tie-break toward the original config. New weights/window
  are adopted only if train AUC gains ≥ 0.005 over v1.0; otherwise
  v1.0 weights/window stay and only tiers are recalibrated.
- Tiers target the 40th/70th/90th percentiles of train daily EDSI
  (rounded to 5), subject to train feasibility: each tier ≥ 3% of
  district-days, mean next-14d admissions strictly increasing, median
  non-decreasing, weekly HIGH+ alert rate within [0.15, 0.50].
- Analysis-only, not adopted: 7-day-mean temperature/RH aggregation
  (needs ingestion logic changes) and a seasonal-baseline blend
  (EDSI stays purely environmental; blending is later-phase work).

## Limitations

- Admissions ≠ infections: DGHS counts hospital admissions reported to the
  control room; home-managed and unreported infections are absent, and
  reporting completeness varies by district and year.
- Dhaka is 35.0% of all admissions in the panel; pooled metrics are
  Dhaka-weighted, so per-district medians are reported alongside.
- Weather is a district-centre grid estimate, not a district average.
- EDSI is a suitability heuristic; this backtest measures
  association/discrimination, not causal effect. v1.0 weights were
  hand-set; v1.1 weights/tiers were selected on train 2022–2024 only
  (Phase 2.5 protocol above), so train metrics for v1.1 are
  selection-biased and only the held-out 2025–26 comparison is an
  unbiased estimate — and it is a single evaluation, not a guarantee.
  For v1.2 (Phase 2.6) the test period had already been inspected
  once, so its test numbers are a disclosed, non-pristine comparison;
  selection itself remained train-only.
- Seasonality confounds lead-time correlation: both EDSI and admissions
  peak in the monsoon, which is why seasonal/persistence baselines matter.

## Recalibration outcome (2026-12-26)

Train-only selection over 198 candidates picked rain 0.50 / temp 0.25 /
RH 0.25 with a 28-day rain window (t−28..t) — the candidate closest to
v1.0 within 0.002 AUC of the best (0.7554); tiers 60/85/95 from train
quantile targets under monotonic-calibration constraints. Train AUC
0.7412 (v1.0) → 0.7539 (v1.1). Single held-out 2025–26 evaluation:
AUC 0.7188 → **0.7363**, PR-AUC 0.4392 → 0.4692, precision@top-10
0.2947 → 0.3032, alert rate 0.612 → 0.410, alert precision
0.400 → 0.454, recall 0.845 → 0.642, 21-day lead Spearman
0.467 → 0.492. CRITICAL share of test district-days fell 49% → 22%;
test calibration medians rise monotonically, though the MODERATE mean
(103.3) still sits slightly above HIGH (93.9). Analysis-only findings:
7-day-mean temp/RH would have raised train AUC to 0.7514 with v1.0
weights (needs ingestion changes, not adopted); a 50/50 seasonal rank
blend reached train AUC 0.8125 on the seasonal subset vs 0.7840 for
EDSI alone (not adopted; EDSI stays purely environmental).

## Recall-protecting recalibration (Phase 2.6, 2026-12-26)

v1.1's recall drop (test 0.845 → 0.642) led Maruf to choose a
recall-protecting protocol before publishing. Protocol declared and
committed before selection (`validation/recalibrate_recall_edsi.py`
docstring, commit d47402b); rationale from train numbers + product
reasoning only (an early-warning system should not miss outbreaks).

- **Disclosure:** 2025–26 test had already been inspected once for the
  v1.1 tradeoff decision, so it is not pristine for choosing between
  protocols. Selection used 2022–2024 train only; the frozen config
  was evaluated on test exactly once, with no re-tuning afterwards.
  Prospective scoring (Phase 5) is the clean future proof.
- Objective: maximize train outbreak-week AUC subject to train alert
  recall ≥ 0.80 (v1.0 train 0.8484) and train weekly alert rate
  ≤ 0.55 (v1.0 train 0.605), where alert = weekly-mean EDSI (w−2)
  ≥ HIGH threshold (production alerting keys off HIGH/CRITICAL).
  Predeclared relaxation levels L1–L4 and an adoption guardrail
  (train AUC ≥ v1.0's 0.7412) are in the script docstring.
- Search space: same 198 weight/window candidates × HIGH threshold
  40–85 (step 5), MODERATE/CRITICAL triples under the same tier
  feasibility rules as Phase 2.5 (≥3% per tier, mean next-14d
  admissions strictly increasing, median non-decreasing).
- **Feasible at L1 (strictest).** Chosen: v1.1's exact weights/window
  (rain 0.50 / temp 0.25 / RH 0.25, t−28..t) with tiers **60/70/95**
  — only HIGH lowered 85 → 70. Train: AUC 0.7539, alert rate 0.5449,
  precision 0.374, recall 0.8322 (v1.0 train: 0.7412 / 0.605 /
  0.3435 / 0.8484; v1.1 train: 0.7539 / 0.4432 / 0.4164 / 0.7535).
  Train calibration monotonic in mean and median.
- Single 2025–26 evaluation (n=6,016): **v1.2 AUC 0.7363, PR-AUC
  0.4692, P@top-10 0.3032** (identical to v1.1 — same score),
  alert rate **0.5447**, precision **0.4101**, recall **0.7702**
  (v1.1: 0.4104 / 0.454 / 0.6424; v1.0: 0.6119 / 0.4004 / 0.8447).
  Recall target 0.80 was **not** met on test — reported as-is, no
  further tuning. CRITICAL share 21.9% (same as v1.1); test
  calibration medians monotonic (2 → 5 → 11 → 27), small MODERATE
  tier mean (133.4) above HIGH (93.6).
- Adopted in code as `v1.2-recall-calibrated`; v1.1 was never
  deployed. Reproduce: `recalibrate_recall_edsi.py --phase tune`,
  then `--phase final`, then `backtest_edsi.py`.
