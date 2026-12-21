# SolaraEcho Evaluation Harness (v0.1)

**Story:** `SE-MVP-S12` (#16)  
**Epic:** `SE-MVP-E04` (#14) Evaluation and reliability  
**Modules:** `backend/app/solaraecho/evaluation/{metrics.py, harness.py}`

---

## 1. Error Metrics and Residual Sign Convention

All residuals are defined in decibels as:

```text
residual_db = predicted_db - reference_db
```

For `N > 0` finite residuals `r_1, ..., r_N`:

- **Signed bias (dB):** `mean(r_i)` — positive indicates over-prediction; negative indicates under-prediction.
- **MAE (dB):** `mean(|r_i|)` — mean absolute error.
- **RMSE (dB):** `sqrt(mean(r_i^2))` — root mean square error.
- **Max absolute error (dB):** `max(|r_i|)`.

Non-finite (`NaN`, `±Inf`) or boolean values are rejected explicitly with `ModelValidationError`.

---

## 2. Empty and Missing-Data Behavior

- **Empty dataset (`N = 0`):** `compute_error_metrics([])` returns
  `EvaluationMetricSummary(sample_count=0, skipped_count=..., mae_db=None, rmse_db=None, signed_bias_db=None, max_abs_error_db=None, is_empty=True)`.
  The harness never divides by zero and never fabricates `0.0 dB` error for missing data.
- **Missing reference values:** Samples with both `reference_path_loss_db is None` and
  `reference_received_power_dbm is None` are recorded with `status = "missing_reference"`,
  increment `missing_reference_samples` and `skipped_count`, and are omitted from aggregate
  metrics without aborting the run.
- **Partial references:** If only one of `reference_path_loss_db` or
  `reference_received_power_dbm` is present, the available metric is scored while the
  missing channel increments its own `skipped_count`.
- **Prediction errors:** Domain errors (`UnknownModelError`, `ModelValidationError`,
  `ModelApplicabilityError`, `ModelContractError`) are recorded with `status = "prediction_error"`
  and their machine `error_code` / `error_message` without crashing the batch run.

---

## 3. Spatial Holdout Grouping

Each `EvaluationSample` accepts an optional `geographic_group` identifier (defaulting to
`"ungrouped"` when omitted). The harness supports:

- Per-group metrics in `report.metrics_by_geographic_group` (deterministic sorted keys).
- Group filtering via `include_groups` and `exclude_groups` on `evaluate_dataset()` and
  `evaluate_analytical_fixtures()`.
- Leak-free spatial partitioning via `split_by_geographic_group(samples, holdout_groups=...)`
  for Phase 3 calibrated observation holdouts.

---

## 4. Synthetic Results vs. Empirical Accuracy

Every `EvaluationReport` enforces `empirical_accuracy_claimed: Literal[False] = False`,
labels analytical runs `dataset_kind = "synthetic_analytical"`, and embeds an explicit
disclaimer stating that synthetic verification validates mathematical implementation only
and makes no claim of empirical real-world accuracy.
