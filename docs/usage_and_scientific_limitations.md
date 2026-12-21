# SolaraEcho v0.1 — Usage Guide, Reproducible Demo, and Scientific Limitations

**Story:** `SE-MVP-S17` (#23)  
**Epic:** `SE-MVP-E06` (#22) Documentation and release  
**Release Target:** `v0.1 — Terrestrial Propagation Laboratory`

---

## 1. Quick Start and Reproducible End-to-End Demo

SolaraEcho v0.1 is completely stateless: no database, worker, GPU, SDR, or external dataset is
required.

### 1.1 Backend Setup and API Server

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]" uvicorn
uvicorn app.main:app --reload --port 8000
```

Interactive OpenAPI documentation is served at `http://localhost:8000/docs` and the raw
schema at `http://localhost:8000/openapi.json`.

### 1.2 Model Discovery Example (`GET /api/v1/solaraecho/models`)

```bash
curl -s http://localhost:8000/api/v1/solaraecho/models | jq '{
  schema_version,
  models: [.models[] | {model_id, version, display_name, is_empirically_calibrated}]
}'
```

Expected response summary:

```json
{
  "schema_version": "0.1",
  "models": [
    {
      "model_id": "fspl",
      "version": "0.1.0",
      "display_name": "Free-Space Path Loss (FSPL)",
      "is_empirically_calibrated": false
    },
    {
      "model_id": "log_distance",
      "version": "0.1.0",
      "display_name": "Log-Distance Path Loss",
      "is_empirically_calibrated": false
    }
  ]
}
```

### 1.3 Reproducible FSPL Demo (`POST /api/v1/solaraecho/predict`)

5 W (`36.9897 dBm`) VHF 2m transmitter at `146.52 MHz`, ~`4.993 km` WGS84 meridian path
(`36.100° N` to `36.145° N`, `-115.200° E`), zero antenna gains and zero additional losses:

```bash
curl -s -X POST http://localhost:8000/api/v1/solaraecho/predict \
  -H "Content-Type: application/json" \
  -d '{
    "schema_version": "0.1",
    "model_id": "fspl",
    "transmitter": {
      "coordinates": { "latitude": 36.1, "longitude": -115.2 },
      "power_dbm": 36.98970004336019,
      "antenna_gain_dbi": 0.0
    },
    "receiver": {
      "coordinates": { "latitude": 36.145, "longitude": -115.2 },
      "antenna_gain_dbi": 0.0
    },
    "frequency_mhz": 146.52,
    "additional_losses_db": 0.0,
    "model_parameters": {}
  }' | jq '{
    schema_version,
    model,
    distance_km,
    path_loss_db,
    received_power_dbm,
    empirical_validation_status,
    unsupported_metrics: [.unsupported_metrics[].name]
  }'
```

Expected analytical output:

- `distance_km`: `4.993257... km` (`4993.26 m` on WGS84)
- `path_loss_db`: `89.7334 dB` (at exact `5.000 km`: `89.7451 dB`)
- `received_power_dbm`: `-52.7437 dBm` (at exact `5.000 km`: `-52.7554 dBm`)
- `empirical_validation_status`: `"unvalidated_analytical_baseline"`

### 1.4 Reproducible Log-Distance Demo (Deterministic & Seeded Shadowing)

Deterministic mean prediction (`shadowing_std_db = 0.0`) at `d0 = 100 m`, `L(d0) = 55.77 dB`,
`n = 3.0`:

```bash
curl -s -X POST http://localhost:8000/api/v1/solaraecho/predict \
  -H "Content-Type: application/json" \
  -d '{
    "schema_version": "0.1",
    "model_id": "log_distance",
    "transmitter": {
      "coordinates": { "latitude": 0.0, "longitude": 0.0 },
      "power_dbm": 36.98970004336019,
      "antenna_gain_dbi": 0.0
    },
    "receiver": {
      "coordinates": { "latitude": 0.0, "longitude": 0.008983152841195215 },
      "antenna_gain_dbi": 0.0
    },
    "frequency_mhz": 146.52,
    "additional_losses_db": 0.0,
    "model_parameters": {
      "reference_distance_m": 100.0,
      "reference_loss_db": 55.77,
      "path_loss_exponent": 3.0,
      "shadowing_std_db": 0.0
    }
  }' | jq '{distance_m, path_loss_db, received_power_dbm, parameters_used}'
```

Expected analytical output: `distance_m ≈ 1000.0 m`, `path_loss_db = 85.77 dB`,
`received_power_dbm ≈ -48.7803 dBm`. Adding `"shadowing_std_db": 3.5` and
`"random_seed": 2026` produces a reproducible synthetic Gaussian realization that repeats
identically across calls.

### 1.5 Running the Evaluation Harness and Frontend Observatory

**Evaluation harness (Python):**

```bash
cd backend
python -c "from app.solaraecho.evaluation import evaluate_analytical_fixtures; print(evaluate_analytical_fixtures().model_dump_json(indent=2))"
```

**Frontend Observatory (React + Vite):**

```bash
cd frontend
npm ci
npm run dev
```

Open the local URL printed by Vite and navigate to `#/solaraecho` to run the five bundled
demonstration scenarios (`EXP-001` through `EXP-005`), inspect the six-stage Signal Journey,
explore hypothetical distance curves, and compare A/B scenarios.

---

## 2. Scientific Models, Equations, and Unit Semantics

### 2.1 Canonical Units

| Quantity | External Request / UI | Internal Core | Constraints |
| --- | --- | --- | --- |
| Geodetic coordinates | WGS84 decimal degrees (`latitude`, `longitude`) | WGS84 decimal degrees | `lat ∈ [-90, 90]`, `lon ∈ [-180, 180]`, non-coincident |
| Separation distance | Reported in `km` and `m` | `distance_m` (`m`) | Finite, `> 0` |
| Carrier frequency | `frequency_mhz` (`MHz`) | `frequency_hz` (`Hz`) | Finite, `> 0` |
| Transmit / received power | `power_dbm` (`dBm`; UI converts from `W`) | `dBm` | Finite (`W > 0`) |
| Antenna gains | `antenna_gain_dbi` (`dBi`) | `dBi` | Finite (any sign; negative = sub-isotropic) |
| Path & additional losses | `path_loss_db`, `additional_losses_db` (`dB`) | `dB` | Finite (`additional_losses_db >= 0`) |

### 2.2 Equations

1. **WGS84 Geodesic Distance (`backend/app/solaraecho/geodesy.py`):**
   - Vincenty's ellipsoidal inverse formula on the WGS84 reference ellipsoid
     (`a = 6,378,137.0 m`, `f = 1 / 298.257223563`, `b = a(1 - f)`) with shortest-arc
     longitude wrapping across `±180°` and an IUGG mean-radius (`6,371,008.7714 m`)
     Haversine fallback for near-antipodal coordinate pairs.
2. **Free-Space Path Loss (`backend/app/solaraecho/models/fspl.py`, ITU-R P.525):**
   ```text
   FSPL(dB) = 20 * log10(4 * pi * d_m * f_Hz / c),   c = 299,792,458 m/s
            = 32.44778322... + 20 * log10(d_km) + 20 * log10(f_MHz)
   ```
3. **Log-Distance Baseline (`backend/app/solaraecho/models/log_distance.py`):**
   ```text
   PL(d) = PL(d0) + 10 * n * log10(d / d0) + X_sigma,   d >= d0,  d0 > 0,  n > 0
   ```
   where `X_sigma = 0` by default, or `N(0, sigma^2)` sampled from an isolated seeded PRNG
   (`random.Random(random_seed).gauss(0.0, shadowing_std_db)`).
4. **Power Conversion and Link Budget (`backend/app/solaraecho/link_budget.py`):**
   ```text
   P_dBm  = 10 * log10(P_W * 1000)
   Pr_dBm = Pt_dBm + Gt_dBi + Gr_dBi - PL_dB - additional_losses_dB
   ```
5. **Evaluation Metrics (`backend/app/solaraecho/evaluation/metrics.py`):**
   ```text
   residual_db    = predicted_db - reference_db
   signed_bias_db = mean(residual_db)
   MAE_dB         = mean(|residual_db|)
   RMSE_dB        = sqrt(mean(residual_db^2))
   ```

---

## 3. Architecture Overview

```text
Radio Atlas Shell (#/solaraecho)
  └── frontend/src/solaraecho/         (Observatory UI, RotaryDials, GeometricPathView, SignalJourney, ResultsPanel)
        └── frontend/src/api/solaraecho.ts
              │  GET  /api/v1/solaraecho/models
              │  POST /api/v1/solaraecho/predict
              ▼
  backend/app/api/routes/solaraecho.py (FastAPI routes + Radio Atlas APIError mapping)
        └── backend/app/solaraecho/service.py  (PredictionService — pure stateless composition)
              ├── registry.py          (Deterministic ModelRegistry keyed by model_id + version)
              ├── protocol.py          (PropagationModel Protocol, ModelCapabilities, ApplicabilityRange)
              ├── models/              (FreeSpacePathLossModel, LogDistancePathLossModel)
              ├── geodesy.py           (WGS84 Vincenty + antipodal fallback)
              ├── link_budget.py       (Link budget + W/dBm utilities)
              └── schemas.py / errors.py

Independent Evaluation Core:
  backend/app/solaraecho/evaluation/   (analytical_fixtures_v0_1.json, metrics.py, harness.py)
```

- **Zero database coupling:** `backend/app/solaraecho/` and `backend/app/api/routes/solaraecho.py`
  never import SQLAlchemy, psycopg, or `app.config`.
- **Radio Atlas conventions:** Follows [ADR-001](adr/adr-001-radio-atlas-integration-audit.md)
  (`/api/v1/solaraecho/*`, flat `extra="forbid"` Pydantic responses, structured `APIError`
  422/500 envelopes, `backend/tests/{unit,integration}/solaraecho/`, `frontend/src/solaraecho/`,
  and hash routing `#/solaraecho`).

---

## 4. Scientific Limitations and Synthetic vs. Field Validation

### 4.1 Explicit v0.1 Non-Goals (`unsupported_metrics`)

Every prediction response declares the following five metrics as `supported: false`:

- `angle_of_arrival_deg` — no directional multipath or antenna-array modeling.
- `terrain_clearance_m` — no digital elevation models (DEM) or Fresnel-zone obstruction checks.
- `coverage_probability` — analytical losses do not establish real-world reachability.
- `hf_skywave_reachability` — ionospheric HF skywave propagation is out of scope.
- `empirical_confidence_interval_db` — no calibrated field dataset exists in v0.1.

In the UI, the connecting line between TX and RX markers is explicitly labeled a
**geometric coordinate path** — never a simulated RF ray trajectory, terrain profile, or
coverage overlay.

### 4.2 Synthetic Validation vs. Empirical Field Validation

| Dimension | v0.1 Synthetic Validation (Completed) | Phase 3+ Empirical Field Validation (Deferred) |
| --- | --- | --- |
| Reference data | Independent closed-form analytical fixtures (`analytical_fixtures_v0_1.json`) | Calibrated field RSSI / received-power measurements with documented antenna & receiver metadata |
| What low MAE/RMSE proves | Correct mathematical implementation, unit conversions, and WGS84 geodesy | Real-world predictive accuracy in a specific band and environment |
| Spatial holdouts | Scaffolding verified (`geographic_group`, `split_by_geographic_group`) | Mandatory geographic holdouts across independent locations before any accuracy claim |
| Accuracy claim status | `empirical_accuracy_claimed: false` (`unvalidated_analytical_baseline`) | Environment-specific error targets defined only after baseline field measurements exist |

> **Important:** Future Radio Atlas / SolaraSignal spot detections are reception summaries,
> not automatically calibrated path-loss observations.

---

## 5. Deferred Roadmap Work

| Roadmap Phase | Deferred Items Beyond v0.1 |
| --- | --- |
| Phase 2 (remaining) | Terrestrial terrain-profile / DEM adapter, Fresnel clearance, radio-horizon checks |
| Phase 3 | Calibrated field observation schema, provenance ingestion, quality filters, geographic spatial holdout benchmarks |
| Phase 4 | Urban/indoor models (ITU-R P.1812, ITU-R P.1238), building/material imports, Sionna RT GPU evaluation |
| Phase 5 | Residual ML corrections, uncertainty calibration, OOD detection (gated on beating physics baselines on spatial holdouts) |
| Phase 6 (remaining) | Coverage heatmaps, observed-vs-predicted overlays, batch jobs, saved experiments, Antenna Pattern Laboratory (`DF-036`) |
| Phase 7 (remaining) | Latency/memory benchmarking, background workers, drift dashboards, service-extraction decision |

---

## 6. Related Documentation

- [ADR-001: Radio Atlas Integration Audit](adr/adr-001-radio-atlas-integration-audit.md)
- [Contracts & Unit Semantics](../backend/docs/architecture/SolaraEcho_Contracts.md)
- [Physics Engine Specification](../backend/docs/architecture/SolaraEcho_Physics_Engine.md)
- [API Specification](../backend/docs/api/SolaraEcho_API.md)
- [Analytical Fixture Provenance](../backend/docs/architecture/SolaraEcho_Analytical_Fixtures.md)
- [Evaluation Harness Specification](../backend/docs/architecture/SolaraEcho_Evaluation_Harness.md)
- [Release Readiness & Handoff (v0.1)](release_readiness_v0_1.md)
