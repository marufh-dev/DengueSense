# Risk Methodology — EDSI v1.2-recall-calibrated

## 1. Scientific Interpretation
EDSI (`0–100`) is a **provisional, explainable heuristic** measuring meteorological suitability for *Aedes aegypti* breeding and transmission. It is **not** a clinical infection probability and does **not** predict confirmed dengue outbreaks.

## 2. Normalized Environmental Formula
$$\text{EDSI} = 100 \times (0.5000 \cdot S_R + 0.2500 \cdot S_T + 0.2500 \cdot S_H)$$

- **Rainfall Suitability ($S_R$, weight `0.5000`):** Computed over rainfall summed t−28..t (`0.05` at ≤5 mm, rising linearly to `0.70` at 80 mm, peaking at `1.0` for 250–450 mm, tapering to `0.90` above 450 mm).
- **Temperature Suitability ($S_T$, weight `0.2500`):** Piecewise curve peaking at `28.0°C` (`1.0`), favorable `25–32°C` (`>= 0.80`), tapering to `0.0` outside `16–38°C`.
- **Humidity Suitability ($S_H$, weight `0.2500`):** `0.0` at ≤40% RH, rising to `0.45` at 70% RH, and saturating at `1.0` above 85% RH.

## 3. Risk Categories & Missing Data
- `CRITICAL`: `95.0 – 100.0`
- `HIGH`: `70.0 – 94.9`
- `MODERATE`: `60.0 – 69.9`
- `LOW`: `0.0 – 59.9`
- `NO DATA`: Returned whenever `temp_mean`, `humidity_mean`, or `rainfall_mm` is missing. Missing values are never replaced with `0`.

## 4. Separate Community Signal
`community_signal_score` (`0–100`) is computed independently from active `APPROVED` `WATERLOGGING`, `STAGNANT_WATER`, and `MOSQUITO_ACTIVITY` reports with 14-day linear freshness decay. `SUSPECTED_DENGUE_REPORT` entries and air-quality metrics (`PM2.5`, `PM10`, `AQI`) are excluded from the core EDSI formula.

## 5. Version History & Calibration

- **v1.0 (`v1-heuristic-1.0`)**: hand-set weights rain 0.4375 / temp
  0.3125 / RH 0.2500, rain summed t−21..t, tiers 30/55/75. Backtested
  against DGHS admissions: held-out 2025–26 outbreak-week AUC 0.719,
  but CRITICAL covered ~49% of test district-days (saturated).
- **v1.1 (`v1.1-calibrated`)**: weights/window/tiers selected on
  **train 2022–2024 only** under a predeclared protocol (198 candidate
  configurations; see `validation/README.md`), then evaluated once on
  held-out 2025–26: AUC 0.736, PR-AUC 0.469, alert rate 41% (v1.0:
  61%), alert precision 0.454 / recall 0.642 (v1.0: 0.400 / 0.845).
  Never deployed: the recall drop triggered Phase 2.6.
- **v1.2 (`v1.2-recall-calibrated`, current)**: recall-protecting
  protocol, selection on **train 2022–2024 only** (maximize train AUC
  subject to train alert recall ≥ 0.80 and alert rate ≤ 0.55;
  feasible at the strictest level). Same weights/window as v1.1;
  tiers 60/70/95 (HIGH lowered 85 → 70). Train: AUC 0.754, recall
  0.832, alert rate 0.545. Single 2025–26 evaluation: AUC 0.736
  (same score as v1.1), alert rate 0.545, precision 0.410, recall
  0.770 — better than v1.1's 0.642 but short of the 0.80 train
  target; no re-tuning after seeing it. Disclosure: the test period
  had been inspected once before (v1.1 tradeoff), so it is not
  pristine for protocol choice; prospective scoring is the clean
  future proof. Stored scores carry `model_version`, so historical
  rows keep the version that produced them.
