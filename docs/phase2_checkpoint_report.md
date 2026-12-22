# SolaraEcho — End Phase 2 Decision Checkpoint Report

**Epic:** `SE-P2-E01` (#32) Phase 2 completion: Terrestrial terrain profile and applicability  
**Stories Completed:** `SE-P2-S01` (#42), `SE-P2-S02` (#43), `SE-P2-S03` (#44)  
**Roadmap Checkpoint (p. 3):** *"End Phase 2: Is the terrestrial API useful and technically sound? If not, stabilize it before adding new environments."*  
**Date:** 2026-12-22  
**Recommendation:** **GO — Proceed to Phase 3 (`SE-P3-E01`: Calibrated observation schema and field ingestion)** (subject to owner review).

---

## 1. Checkpoint Assessment

| Evaluation Criterion | Status | Evidence |
| --- | --- | --- |
| Backward-compatible contracts for optional antenna heights, terrain profiles, and Fresnel clearance | PASS | [ADR-002](adr/adr-002-terrain-contracts-and-schema-evolution.md); `schema_version = "0.1"` preserved; `test_terrain_schemas.py` (28 tests) + all existing v0.1 tests pass untouched |
| Pluggable `TerrainProvider` protocol with offline tile adapter and deterministic CI fixtures | PASS | `backend/app/solaraecho/terrain.py` (`TerrainProvider`, `TerrainProviderRegistry`, `DeterministicFixtureTerrainProvider`, `LocalElevationTileAdapter` with bilinear interpolation) |
| Geodesic path sampling, effective Earth-curvature (`k`-factor), and first Fresnel-zone clearance verified against independent closed-form fixtures | PASS | `test_terrain.py` verifies flat-earth (`10 km @ 146.52 MHz`, `20 km @ 915 MHz`), single knife-edge obstacle, antimeridian SLERP sampling, and missing-tile graceful degradation |
| Expanded terrestrial applicability checks unified across registered models | PASS | `backend/app/solaraecho/applicability.py` (`radio_horizon_distance_m`, `evaluate_terrestrial_applicability`) wired into both `fspl` and `log_distance`; `test_applicability.py` covers radio horizon, LOS obstruction, partial Fresnel obstruction, HF (`< 30 MHz`), sub-THz (`> 100 GHz`), and near-field (`< 10λ`) |
| Discovery and prediction API exposure without regressing stateless v0.1 runtime | PASS | `GET /api/v1/solaraecho/models` exposes `terrain_providers`; `POST /api/v1/solaraecho/predict` activates `terrain_clearance_m` and `fresnel_clearance`, removes `terrain_clearance_m` from `unsupported_metrics` only when verified, degrades missing tiles cleanly on HTTP 200 with advisory warnings, and maps unknown providers/mismatched profiles to structured HTTP 422 errors; zero DB imports verified |
| Scientific honesty and non-claims preserved | PASS | Analytical baselines still declare `supports_terrain = False`, `empirical_validation_status = "unvalidated_analytical_baseline"`, and `empirical_accuracy_claimed = False`; diffraction loss is explicitly not fabricated into `fspl` or `log_distance` path loss |

---

## 2. Recorded Verification Evidence

- **Backend (`backend/`):**
  - `ruff check .` — **All checks passed**
  - `ruff format --check .` — **53 files already formatted**
  - `mypy .` (`strict = true`, `pydantic.mypy`) — **Success: no issues found in 48 source files**
  - `pytest -q` — **259 passed** (234 unit + 25 integration; +49 new Phase 2 tests over v0.1's 210)
  - `python3 scripts/smoke_test.py` — **passed**:
    - `models_discovered`: `["fspl", "log_distance"]`
    - `terrain_providers_discovered`: `["fixture_flat_earth"]`
    - `fspl_path_loss_db`: `89.7334 dB`, `fspl_received_power_dbm`: `-52.7437 dBm`
    - `terrain_clearance_m`: `59.6331 m` (`clear` on 5 km flat-earth fixture with 60 m masts)
    - `evaluation_samples`: `12` (`evaluation_mae_db = 4.04e-08`, `empirical_accuracy_claimed = false`)
    - Database drivers (`sqlalchemy`, `psycopg`, `asyncpg`): **none imported**
- **Frontend (`frontend/`):**
  - Verified clean (`npm run lint`, `npm run build`, `npm run test:ci`) with zero regressions from the additive backend contract extensions.

---

## 3. Ready Next Step — Phase 3 (`SE-P3-E01` – `SE-P3-E03`)

With Phase 2 terrestrial contracts, offline terrain adapters, Fresnel clearance, and
applicability checks stabilized and verified, the next unblocked work in
`SolaraEcho_Phases_3_5_Backlog.json` is **Phase 3: Real-world data pipeline**:

1. **`SE-P3-E01` (#33):** Calibrated observation schema (`SE-P3-S01` #45), field RSSI &
   antenna ingestion (`SE-P3-S02` #46), and quality filters + SHA-256 dataset versioning
   (`SE-P3-S03` #47).
2. **`SE-P3-E02` (#34):** Permitted DEM terrain/land-cover context (`SE-P3-S04` #48) and
   building context / versioned feature tables (`SE-P3-S05` #49).
3. **`SE-P3-E03` (#35):** Calibrated spatial-holdout evaluation (`SE-P3-S06` #50) and the
   first empirical baseline evaluation report + End Phase 3 checkpoint (`SE-P3-S07` #51).
