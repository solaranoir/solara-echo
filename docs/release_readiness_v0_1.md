# SolaraEcho v0.1 — Release Readiness and Handoff

**Story:** `SE-MVP-S18` (#24)  
**Epic:** `SE-MVP-E06` (#22) Documentation and release  
**Milestone:** `v0.1 — Terrestrial Propagation Laboratory`  
**Release Date (Evidence Recorded):** 2026-12-21  
**Deployment Status:** Ready for owner review — **production deployment requires explicit owner approval** (`SolaraEcho_MVP_Backlog.json` `release_policy`).

---

## 1. Release Gate Checklist

All v0.1 release gates from `SolaraEcho_MVP_Brief.md` §6 and `SolaraEcho_MVP_Backlog.json`:

| Release Gate | Status | Verification Evidence |
| --- | --- | --- |
| Both models (`fspl`, `log_distance`) reproduce independently calculated fixtures within documented tolerances | PASS | `backend/app/solaraecho/evaluation/analytical_fixtures_v0_1.json` (12 prediction fixtures, 5 power conversions, 9 boundary cases); `test_analytical_fixtures.py` (28 passed); smoke MAE `4.04e-08 dB`, RMSE `1.34e-07 dB`, signed bias `+3.92e-08 dB` |
| Invalid units, non-finite values, unsupported models, and invalid distances fail predictably | PASS | `test_schemas.py` (46 passed), `test_protocol_and_registry.py` (10 passed), `test_api_predict.py` (15 passed), `test_solaraecho_regression.py` (25 integration tests) — `422` structured Radio Atlas errors (`validation_error`, `unknown_model`, `invalid_model_parameters`, `model_not_applicable`) including JSON-safe `NaN`/`Inf` handling |
| Prediction and discovery APIs expose versioned contracts (`schema_version = "0.1"`) and assumptions | PASS | `GET /api/v1/solaraecho/models` & `POST /api/v1/solaraecho/predict` verified in `test_api_models.py` & `test_api_predict.py` including OpenAPI schema assertions |
| MAE, RMSE, and signed bias verified on hand-calculated residuals; synthetic results clearly labeled; no empirical accuracy claims | PASS | `test_evaluation_harness.py` (11 passed); `dataset_kind = "synthetic_analytical"`, `empirical_accuracy_claimed = False` enforced by schema |
| Complete frontend-to-API workflow succeeds with errors and limitations visible | PASS | `frontend/src/solaraecho/SolaraEchoView.test.tsx`, `units.test.ts`, `api/solaraecho.test.ts` (17 passed); geometric path disclaimer, unsupported metrics table, and freshness error guards verified |
| Required CI checks and smoke tests pass; no unrelated infrastructure changes | PASS | Backend Ruff + strict mypy + 210 pytest + `scripts/smoke_test.py`; Frontend ESLint + `tsc -b && vite build` + Vitest `test:ci` (96.05% lines/stmts, 96.96% funcs); stateless with zero DB/worker changes |
| Rollback, feature-disable approach, usage docs, and remaining roadmap reviewed | PASS | Documented below and in `docs/usage_and_scientific_limitations.md` |
| Production deployment owner approval | PENDING OWNER | Deployment MUST NOT proceed without explicit repository owner sign-off |

---

## 2. Recorded Release Evidence

### 2.1 Backlog Completion Traceability

| Epic | Stories | PR / Merge Commit |
| --- | --- | --- |
| `SE-MVP-E01` (#1) Foundation and contracts | `SE-MVP-S01` (#2), `SE-MVP-S02` (#3), `SE-MVP-S03` (#4) | PR #26 (`dce9b43`) |
| `SE-MVP-E02` (#5) Physics engine | `SE-MVP-S04` (#6) – `SE-MVP-S08` (#10) | PR #27 (`8807016`) |
| `SE-MVP-E03` (#11) API integration | `SE-MVP-S09` (#12), `SE-MVP-S10` (#13) | PR #28 (`6f17938`) |
| `SE-MVP-E05` (#18) Radio Atlas interface | `SE-MVP-S14` (#19) – `SE-MVP-S16` (#21) | PR #29 (`d812ed4`) |
| `SE-MVP-E04` (#14) Evaluation and reliability | `SE-MVP-S11` (#15) – `SE-MVP-S13` (#17) | PR #30 (`57d910e`) |
| `SE-MVP-E06` (#22) Documentation and release | `SE-MVP-S17` (#23), `SE-MVP-S18` (#24) | `feat/se-mvp-e06-documentation-and-release` |

### 2.2 Observed Quality Gate Results

- **Backend (`backend/`):**
  - `ruff check .` — All checks passed
  - `ruff format --check .` — 48 files formatted
  - `mypy .` (`strict = true`, `pydantic.mypy`) — 0 issues across 43 source files
  - `pytest` — **210 passed** (185 unit + 25 integration)
  - `python scripts/smoke_test.py` — **passed**:
    - `models_discovered`: `["fspl", "log_distance"]`
    - `fspl_path_loss_db`: `89.7334 dB`, `fspl_received_power_dbm`: `-52.7437 dBm`
    - `evaluation_samples`: `12` (`failed_samples = 0`)
    - `evaluation_mae_db`: `4.042e-08 dB` (synthetic analytical verification only)
    - `evaluation_rmse_db`: `1.342e-07 dB` (synthetic analytical verification only)
    - `evaluation_signed_bias_db`: `+3.917e-08 dB`
    - `empirical_accuracy_claimed`: `false`
    - Database drivers (`sqlalchemy`, `psycopg`, `asyncpg`): **none imported**
- **Frontend (`frontend/`):**
  - `npm run lint` (ESLint) — 0 errors, 0 warnings
  - `npm run build` (`tsc -b && vite build`) — clean production bundle (`dist/assets/index-*.js`, `index-*.css`)
  - `npm run test:ci` (Vitest + v8 coverage, 85% thresholds) — **17 passed** (3 test files):
    - Statements: **96.05%**
    - Lines: **96.05%**
    - Functions: **96.96%**
    - Branches: **80.94%**

---

## 3. Rollback and Feature-Disable Procedure

Because SolaraEcho v0.1 is **100% stateless** (no database tables, no Alembic migrations,
no background workers, and no persistent user state), disabling or rolling back the release
carries zero data-migration risk.

### 3.1 Feature-Disable Approach (When Integrated into Radio Atlas)

Following Radio Atlas's `backend/app/config.py` pattern (`radio_atlas_qso_stories_enabled`,
ADR-001):

1. **Disable API exposure:** Set `RADIO_ATLAS_SOLARAECHO_ENABLED=false` (or remove
   `api_router.include_router(solaraecho_router)` in `backend/app/api/router.py`). Requests
   to `/api/v1/solaraecho/*` cease cleanly without affecting observations, replay, forecasts,
   or ingestion.
2. **Disable frontend entry point:** Remove the `SolaraEcho` link in
   `frontend/src/AppNav.tsx` and the `"solaraecho"` branch in `frontend/src/appView.ts` /
   `App.tsx`.
3. **Worker isolation (Render):** `backend/app/solaraecho/**` is never imported by
   `app/ingestion/worker`; listing `backend/app/solaraecho/**` under
   `radio-atlas-ingestion.buildFilter.ignoredPaths` in Radio Atlas's `render.yaml` ensures
   SolaraEcho deploys and rollbacks never restart the ingestion worker or drop in-memory
   hourly rollups.

### 3.2 Standalone Repository Rollback

1. Identify the pre-release tag or commit SHA on `main`.
2. Revert the merge commit(s) via `git revert -m 1 <merge-sha>` on a release-fix branch
   and re-run Backend CI + Frontend CI.
3. No database rollback, cache purge, or secret rotation is required.

---

## 4. Handoff and Remaining Roadmap Items

### 4.1 Immediate Owner Actions Before Production Deployment

1. Review and merge PR for `SE-MVP-E06` (`feat/se-mvp-e06-documentation-and-release`).
2. Close completed tracking issues (`#14`–`#18`, `#22`–`#24`) once merged.
3. Explicitly approve whether to tag `v0.1.0` in `solaranoir/solara-echo` and/or integrate
   the audited `backend/app/solaraecho/`, `backend/app/api/routes/solaraecho.py`, and
   `frontend/src/solaraecho/` modules into `solaranoir/radio-atlas` (adding `CORSMiddleware`
   if running standalone backend + frontend on separate origins).

### 4.2 Next Milestone Sequencing (Post-v0.1)

1. **Complete Phase 2 (Terrain & Applicability):** Add terrestrial terrain-profile / DEM
   adapter, Fresnel-zone clearance calculation, and radio-horizon applicability checks.
2. **Phase 3 (Calibrated Observation Pipeline):** Define calibrated measurement records
   (antenna gain, feedline loss, calibrated receiver power, provenance), ingest field data,
   and run spatial holdout benchmarks using `split_by_geographic_group()` before making any
   empirical accuracy claims.
3. **Phase 4 / 5 Checkpoints (Owner-Gated):** Evaluate ITU-R P.1812 / P.1238, Sionna RT,
   and ML residual corrections only when calibrated spatial-holdout evidence justifies the
   added operational complexity.
4. **Phase 6 UI Extensions:** Coverage overlays, observed-vs-predicted views, saved
   experiments, and the deferred Antenna Pattern Laboratory (`DF-036`).
