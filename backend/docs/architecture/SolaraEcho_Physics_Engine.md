# SolaraEcho Physics Engine Specification (v0.1)

**Epic:** `SE-MVP-E02` (#5) Physics engine  
**Stories:** `SE-MVP-S04` (#6), `SE-MVP-S05` (#7), `SE-MVP-S06` (#8), `SE-MVP-S07` (#9), `SE-MVP-S08` (#10)  
**Modules:** `backend/app/solaraecho/{geodesy.py, link_budget.py, service.py, models/}`

---

## 1. Geodesic Distance (`geodesy.py` — `SE-MVP-S04`)

- Implements **Vincenty's inverse ellipsoidal geodesic formula** on the WGS84 reference
  ellipsoid (`a = 6_378_137.0 m`, `f = 1 / 298.257223563`, `b = a * (1 - f)`), requiring
  zero third-party libraries beyond the Python standard library.
- Wraps longitude differences into `[-pi, pi]` so paths crossing the `±180°` antimeridian
  follow the shortest geodesic arc.
- Falls back cleanly to the IUGG mean-radius (`(2a + b) / 3 ≈ 6_371_008.7714 m`) spherical
  Haversine formula when Vincenty iteration does not converge on near-antipodal pairs.
- Coincident coordinates (exact equality, identical poles regardless of longitude, and
  identical latitude across `±180°`) return `0.0` in `geodesic_distance_m()` and raise
  `ModelValidationError(code="zero_distance")` in `prediction_distance_m()`.

---

## 2. Free-Space Path Loss (`models/fspl.py` — `SE-MVP-S05`)

- Registered identifier: `model_id="fspl"`, `version="0.1.0"`.
- Formulation (ITU-R P.525, exact SI `c = 299_792_458 m/s`):

  ```text
  FSPL(dB) = 20 * log10(4 * pi * d_m * f_hz / c)
           = 32.44778322... + 20 * log10(d_km) + 20 * log10(f_MHz)
  ```

- Reference check: `5 km` at `146.52 MHz` yields `89.7451 dB` (within `0.006 dB` of
  `89.74 dB`); doubling distance or frequency adds `20 * log10(2) ≈ 6.0206 dB`.
- Rejects unexpected `model_parameters` with `ModelValidationError`.
- Emits non-fatal physics advisories for near-field distances (`d < 10 * lambda`), HF
  frequencies (`< 30 MHz`, where ionospheric skywave is not modeled), and surface paths
  exceeding `50 km` (where Earth curvature and terrain are not modeled).

---

## 3. Log-Distance Baseline (`models/log_distance.py` — `SE-MVP-S06`)

- Registered identifier: `model_id="log_distance"`, `version="0.1.0"`.
- Formulation:

  ```text
  PL(d) = PL(d0) + 10 * n * log10(d / d0) + X_sigma
  ```

- Required explicit parameters:
  - `reference_distance_m > 0` (`m`)
  - `reference_loss_db` (`dB`, finite)
  - `path_loss_exponent > 0` (dimensionless)
- Optional shadowing parameters:
  - `shadowing_std_db >= 0` (`dB`, default `0.0` -> deterministic mean prediction `X = 0.0`)
  - `random_seed` (`int`, required whenever `shadowing_std_db > 0`, using an isolated
    `random.Random(seed).gauss(0.0, shadowing_std_db)` generator for strict repeatability)
- Rejects `distance_m < reference_distance_m` with `ModelApplicabilityError`.
- Parameters are explicit caller assumptions, not empirically fitted site properties.

---

## 4. Link Budget (`link_budget.py` — `SE-MVP-S07`)

- Power conversion utilities:
  - `watts_to_dbm(W) = 10 * log10(W * 1000)` (rejects `<= 0`, non-finite, and booleans)
  - `dbm_to_watts(dBm) = 10 ** ((dBm - 30) / 10)`
- Link-budget equation:

  ```text
  Pr_dBm = Pt_dBm + Gt_dBi + Gr_dBi - PL_dB - additional_losses_dB
  ```

- Reference check: `5 W` (`36.9897 dBm`), zero gains/losses, and `89.74 dB` path loss
  yields `-52.7503 dBm`.

---

## 5. Prediction Service (`service.py` — `SE-MVP-S08`)

- `create_default_registry()` registers both `"fspl"` (`0.1.0`) and `"log_distance"`
  (`0.1.0`) deterministically.
- `PredictionService.predict(request)` executes purely in memory (no database, FastAPI,
  or external network calls):
  1. Resolves the requested `(model_id, model_version)` from `ModelRegistry`.
  2. Calculates WGS84 geodesic separation distance via `prediction_distance_m()`.
  3. Converts the request to canonical SI `PropagationPathInput`.
  4. Runs `model.predict_path_loss()` and validates output invariants via
     `validate_path_loss_result()`.
  5. Computes `LinkBudgetSummary` via `calculate_link_budget()`.
  6. Returns a versioned `PredictionResponse` (`schema_version="0.1"`,
     `provenance="analytical_modeled"`,
     `empirical_validation_status="unvalidated_analytical_baseline"`, explicit `units`,
     `assumptions`, `warnings`, and `unsupported_metrics`).
