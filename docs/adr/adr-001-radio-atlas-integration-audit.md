# ADR-001: Radio Atlas Integration Points, Reusable Infrastructure, and Convention Alignment

**Status:** Proposed (maps to `ADR-012` when integrated into `solaranoir/radio-atlas`)

**Date:** 2026-12-20

**Authors:** SolaraEcho Architecture (`SE-MVP-S01`, Issue #2)

**Audited Baseline:** `solaranoir/radio-atlas` `main` at commit `da1a72a` (merged PR #290)

---

## Context

SolaraEcho v0.1 (*Terrestrial Propagation Laboratory*) is planned as a stateless analytical
terrestrial propagation module (free-space path loss, configurable log-distance baseline,
link budget, versioned API, fixture-based evaluation harness, and minimal user interface)
designed to integrate with **SolaraSphere: Radio Atlas** (`solaranoir/radio-atlas`).

Prior planning artifacts (`SolaraEcho_Development_Roadmap.pdf`, `SolaraEcho_MVP_Brief.md`,
and `README.md`) proposed provisional directory boundaries (`backend/app/solaraecho/`,
`backend/tests/solaraecho/`, `backend/docs/architecture/solaraecho/`,
`frontend/src/features/solaraecho/`) and route paths (`GET /solaraecho/models`,
`POST /solaraecho/predict`) before auditing the actual Radio Atlas repository. Both the
MVP brief and `SE-MVP-S01` specify that existing Radio Atlas conventions take precedence
over speculative layouts and that no unrelated refactoring of Radio Atlas should occur.

Additionally, SolaraEcho planning artifacts and GitHub issues currently reside in
`solaranoir/solara-echo`, requiring a repository layout that can be developed, linted,
type-checked, and tested independently in `solaranoir/solara-echo` while remaining
drop-in compatible with `solaranoir/radio-atlas`.

---

## Audit Findings: Existing Radio Atlas Infrastructure and Conflicts

### 1. Backend Routing, Versioning, and Error Handling

- **Reusable infrastructure:**
  - `backend/app/main.py` (`create_app()`) configures FastAPI (`title="SolaraSphere: Radio Atlas API"`),
    structured logging (`configure_logging()`), CORS (`radio_atlas_cors_origins`), middleware
    (`request_id_middleware`, `replay_metrics_middleware`, `ai_usage_middleware`), and
    centralized exception handlers.
  - `backend/app/api/router.py` mounts all feature routers under `api_router = APIRouter(prefix="/api/v1")`.
    Each route module lives in `backend/app/api/routes/<feature>.py` with its own prefix
    (e.g., `APIRouter(prefix="/forecasts", tags=["forecasts"])`).
  - `backend/app/api/errors.py` defines `APIError(status_code, code, message)`,
    `APIErrorResponse`, `ValidationErrorResponse`, and handlers for `APIError`,
    `RequestValidationError` (422, with `_json_safe_errors` so `ValueError` in Pydantic
    validators serializes safely rather than turning into a 500), `ResponseValidationError`
    (500), and PostgreSQL `QueryCanceled` (503).
- **Conflicts identified:**
  1. **Route prefix:** SolaraEcho `README.md` listed `GET /solaraecho/models` and
     `POST /solaraecho/predict`. Under Radio Atlas `api_router`, these MUST be mounted at
     `GET /api/v1/solaraecho/models` and `POST /api/v1/solaraecho/predict`.
  2. **Success response envelope vs. flat Pydantic models:** Radio Atlas `coding_standards.md`
     §11 sketches a `{"data": ..., "meta": ...}` envelope, but every implemented route
     (`forecasts.py`, `observations.py`, `statistics.py`, `anomalies.py`, `qso_stories.py`)
     returns flat, strongly-typed Pydantic response models with `ConfigDict(extra="forbid")`
     directly, while error responses strictly use `{"error": {"code": ..., "message": ...}}`
     (plus `details` on 422 validation errors).

### 2. Backend Configuration, Database Coupling, and Statelessness

- **Reusable infrastructure:**
  - `backend/app/config.py` uses `pydantic_settings.BaseSettings` (`Settings`, cached via
    `@lru_cache` in `get_settings()`) and feature flags such as
    `radio_atlas_qso_stories_enabled: bool = False`.
- **Conflicts / constraints identified:**
  1. `Settings` declares `radio_atlas_database_url: str` as a **required** setting with no
     default. Importing or calling `get_settings()` inside SolaraEcho domain code would
     implicitly require database configuration and violate the MVP statelessness requirement
     ("No new database, GPU, SDR or external dataset required") and `coding_standards.md` §13
     (domain logic independent of FastAPI, SQLAlchemy, Redis, HTTP clients).
  2. SolaraEcho routes (`SE-MVP-E03`) must NOT inject `Depends(get_db)` and must execute
     purely in memory. When integrated into Radio Atlas, an optional feature flag
     `radio_atlas_solaraecho_enabled: bool = False` in `Settings` provides clean rollback
     without touching database or ingestion settings.

### 3. Backend Domain Modeling and Existing Forecast Subsystem

- **Reusable infrastructure / patterns:**
  - `backend/app/forecast/models.py` uses frozen, strict Pydantic v2 domain models
    (`ConfigDict(frozen=True, extra="forbid")`) and an explicit post-prediction contract
    verifier (`check_forecast()` / `ForecastContractError`).
  - `backend/app/forecast/base.py` and `service.py` define `ForecastModel(ABC)` (`name`,
    `version`, `supports()`, `ForecastUnavailableError`) and `ForecastService` with model
    lookup and explicit `"unknown_model"` rejection (mapped to HTTP 422 in
    `backend/app/api/routes/forecasts.py`).
- **Boundary distinction (avoid conflation):**
  - `app/forecast/` models **asynchronous, database-backed HF amateur-radio band/station
    opening forecasts** over hourly PostgreSQL rollups.
  - SolaraEcho models **synchronous, stateless, point-to-point terrestrial propagation path
    loss and link budgets** via a `typing.Protocol` (`PropagationModel`, matching
    `coding_standards.md` §12 and `SE-MVP-S03`).
  - SolaraEcho MUST remain isolated under `backend/app/solaraecho/` with zero coupling to
    or refactoring of `backend/app/forecast/`.

### 4. Geodesy and Third-Party Dependencies

- **Audit finding:**
  - Radio Atlas `backend/app/` contains **no** geodesic or great-circle distance utility.
    The only great-circle helper in Radio Atlas is
    `frontend/src/globe/utilities/greatCirclePath.ts`, which performs Three.js unit-sphere
    SLERP to generate 3D globe coordinates (`GlobeCoordinates`) and does not compute
    physical surface distance in meters or kilometers.
  - `frontend/src/globe/utilities/geographicCoordinates.ts` defines
    `GeographicCoordinates { latitude: number; longitude: number }` in decimal degrees.
  - `backend/pyproject.toml` does **not** currently declare `geographiclib` or `hypothesis`.
- **Conflict / dependency policy:**
  - Adding third-party dependencies (`geographiclib`, `hypothesis`) to Radio Atlas requires
    explicit owner approval and Render build compatibility checks. For `SE-MVP-E01`, no new
    runtime dependencies beyond `pydantic` are needed. `SE-MVP-S04` should either use an
    owner-approved `geographiclib` dependency or a documented WGS84 / great-circle utility
    in standard-library Python.

### 5. Backend Tooling, Testing, CI, and Deployment Isolation

- **Reusable infrastructure:**
  - `backend/pyproject.toml`: Python `>=3.12`, `hatchling` wheel build (`packages = ["app"]`),
    `ruff` (`target-version = "py312"`, `line-length = 100`, lint rules `E, F, I, B, UP, SIM`,
    `known-first-party = ["app"]`), `mypy` (`strict = true`, `plugins = ["pydantic.mypy"]`,
    `files = ["app", "tests"]`), and `pytest` (`minversion = "8.0"`, `pythonpath = ["."]`,
    `asyncio_mode = "auto"`, `--strict-markers`, `--strict-config`).
  - `.github/workflows/ci.yml`: runs `ruff check .`, `ruff format --check .`, `mypy .`,
    `alembic upgrade head`, `pytest`, and `python -m pip install .` inside `backend/`.
  - `render.yaml`: deploys `radio-atlas-api`, `radio-atlas-ingestion` (worker), and
    `radio-atlas-frontend`. The ingestion worker's `buildFilter.ignoredPaths` explicitly
    excludes `backend/app/ai/**` (guarded by `tests/unit/ingestion/test_worker_imports.py`)
    so API-only features never trigger worker restarts that drop in-memory hourly rollups.
- **Conflicts identified:**
  1. **Test directory layout:** SolaraEcho planning docs proposed `backend/tests/solaraecho/`.
     Radio Atlas separates tests into `backend/tests/unit/<module>/` and
     `backend/tests/integration/<module>/`.
  2. **Documentation directory layout:** SolaraEcho Roadmap proposed
     `backend/docs/architecture/solaraecho/`. Radio Atlas places ADRs in root `docs/adr/`
     and backend module specifications in `backend/docs/architecture/`.
  3. **Worker isolation:** When integrated into Radio Atlas, `backend/app/solaraecho/**`
     must never be imported by `app/ingestion/worker` and should be added to
     `radio-atlas-ingestion.buildFilter.ignoredPaths` in `render.yaml`.

### 6. Frontend Navigation, Layout, Visualization, and CI

- **Reusable infrastructure:**
  - React 19, TypeScript ~6.0 (strict), Vite 8, Vitest 4 + React Testing Library, Playwright
    e2e, ESLint 10, Zustand 5, Three.js 0.185 (`frontend/package.json`).
  - Hash-based view routing without React Router: `frontend/src/appView.ts` (`AppView` union,
    `VIEW_HASH`, `viewForHash()`, `useAppView()` via `useSyncExternalStore` + `hashchange`),
    `frontend/src/AppNav.tsx`, and `frontend/src/App.tsx`.
  - Typed API clients in `frontend/src/api/<feature>.ts` using `VITE_API_BASE_URL`
    (default `http://localhost:8000`) and structured API error classes (e.g.,
    `ForecastRequestError` in `frontend/src/api/forecasts.ts`).
  - Existing 3D globe rendering in `frontend/src/globe/components/GlobeRenderer.tsx` and
    `frontend/src/globe/utilities/greatCirclePath.ts` (ADR-001, ADR-010).
- **Conflicts identified:**
  1. **Frontend feature directory:** SolaraEcho proposed `frontend/src/features/solaraecho/`.
     Radio Atlas has **no `src/features/` directory**; top-level feature modules live directly
     under `frontend/src/<feature>/` (`globe/`, `forecasts/`, `statistics/`, `anomalies/`,
     `replay/`, `stories/`, `timeline/`) with API clients in `frontend/src/api/<feature>.ts`.
  2. **Map visualization:** Radio Atlas uses a 3D Three.js globe, not a 2D map library
     (Leaflet/Mapbox). `SE-MVP-S15` must either reuse the Three.js globe/path utilities or a
     lightweight geometric SVG/canvas preview without adding unapproved heavy map libraries,
     and must explicitly label the connecting line as geometric rather than a simulated RF
     ray trajectory.
  3. **Styling:** Although `coding_standards.md` §22 references Tailwind, the actual Radio
     Atlas frontend uses plain CSS (`index.css`, `App.css`, feature stylesheets) and does not
     install Tailwind. SolaraEcho frontend work (`SE-MVP-E05`) must match the existing CSS
     convention rather than introducing Tailwind.
  4. **CI coverage allowlist:** `frontend/package.json` `test:ci` enumerates explicit
     `--coverage.include=...` globs with 85% thresholds (`lines`, `functions`, `statements`).
     `SE-MVP-E05` must add `src/solaraecho/**` and `src/api/solaraecho.ts` to `test:ci`.

---

## Decision

1. **Adopt Radio Atlas conventions over speculative planning layouts:**
   - **Backend package:** `backend/app/solaraecho/` (pure domain contracts, models, registry,
     physics, service, and evaluation; zero imports of FastAPI, SQLAlchemy, or `app.config`).
   - **Backend tests:** `backend/tests/unit/solaraecho/` and
     `backend/tests/integration/solaraecho/` (replacing proposed `backend/tests/solaraecho/`).
   - **Backend API routes (`SE-MVP-E03`):** `backend/app/api/routes/solaraecho.py` mounted on
     `api_router` under `/api/v1`, exposing `GET /api/v1/solaraecho/models` and
     `POST /api/v1/solaraecho/predict` with flat `extra="forbid"` Pydantic responses and
     Radio Atlas `APIError` error mapping.
   - **Documentation:** Root `docs/adr/` for ADRs (matching Radio Atlas `docs/adr/`) and
     `backend/docs/architecture/` for backend contract specifications.
   - **Frontend (`SE-MVP-E05`):** `frontend/src/solaraecho/` and
     `frontend/src/api/solaraecho.ts` (replacing proposed `frontend/src/features/solaraecho/`),
     integrated via `AppView` hash route `#/solaraecho` in `appView.ts` / `AppNav.tsx` /
     `App.tsx`, using existing plain CSS conventions and `GeographicCoordinates`
     (`latitude`, `longitude`) field naming.
2. **Enforce identical Python quality gates in `solaranoir/solara-echo`:**
   - Provide `backend/pyproject.toml` matching Radio Atlas's exact Python 3.12, `hatchling`,
     `ruff` (`line-length = 100`, `E/F/I/B/UP/SIM`), `mypy` (`strict = true`,
     `pydantic.mypy`), and `pytest` (`minversion = "8.0"`, `--strict-markers`,
     `--strict-config`) configuration so all SolaraEcho commits pass Radio Atlas CI checks
     out of the box.
3. **Keep `app/solaraecho/` strictly decoupled from `app/forecast/`, DB, and worker:**
   - Define a dedicated `PropagationModel` `typing.Protocol` and deterministic `ModelRegistry`
     independent of `app/forecast/base.py`.
   - Perform zero refactoring of existing Radio Atlas modules.

---

## Alternatives Considered

### Option 1: Keep the speculative planning paths (`backend/tests/solaraecho/`, `frontend/src/features/solaraecho/`, unprefixed `/solaraecho/*`)

**Advantages**

- Matches early planning documents verbatim without updating path references.

**Disadvantages**

- Breaks consistency with every existing Radio Atlas backend test directory, API route
  prefix (`/api/v1`), and frontend feature folder.
- Violates the MVP Brief mandate that "existing API, CI and deployment conventions take
  precedence over speculative file layouts."

### Option 2: Extend Radio Atlas's existing `backend/app/forecast/` subsystem

**Advantages**

- Reuses `ForecastModel(ABC)` and `ForecastService` scaffolding.

**Disadvantages**

- `ForecastModel` is async, hourly-rollup-based, and coupled to PostgreSQL history loading
  and amateur-radio callsign/band targets.
- Conflates observational HF time-series forecasting with stateless terrestrial analytical
  propagation physics, violating separation of concerns and MVP statelessness.

---

## Rationale

Aligning immediately to Radio Atlas's verified layout, strict typing, linting, error
semantics, and coordinate naming eliminates integration friction across Epics `SE-MVP-E02`
through `SE-MVP-E06` while keeping `solaranoir/solara-echo` cleanly buildable and testable
on its own. Keeping SolaraEcho's domain layer free of FastAPI, SQLAlchemy, and `app.config`
guarantees stateless operation with zero database requirements and prevents worker coupling
on Render.

---

## Consequences

### Positive Consequences

- Zero unrelated refactoring of Radio Atlas.
- Every backend file, schema, protocol, and unit test authored in `solaranoir/solara-echo`
  conforms directly to Radio Atlas CI (`ruff`, strict `mypy` with `pydantic.mypy`, `pytest`).
- API error mapping, coordinate field names (`latitude`, `longitude`), and frontend routing
  strategy (`#/solaraecho`) are resolved before physics or API implementation begins.

### Negative Consequences

- Later stories (`SE-MVP-E03`, `SE-MVP-E05`) must reconcile references in earlier planning
  docs (`frontend/src/features/solaraecho/`, `backend/tests/solaraecho/`, `/solaraecho/*`)
  with the audited paths recorded in this ADR.
- No backend geodesic utility can be reused from Radio Atlas; `SE-MVP-S04` must introduce
  one (either stdlib or owner-approved `geographiclib`).

---

## Implementation Notes

- **SE-MVP-S02 (`#3`):** Create `backend/pyproject.toml`, `backend/app/solaraecho/schemas.py`,
  `backend/docs/architecture/SolaraEcho_Contracts.md`, and schema unit tests under
  `backend/tests/unit/solaraecho/`.
- **SE-MVP-S03 (`#4`):** Create `backend/app/solaraecho/errors.py`,
  `backend/app/solaraecho/protocol.py`, `backend/app/solaraecho/registry.py`, and unit tests
  under `backend/tests/unit/solaraecho/`.
- **Future Radio Atlas integration (`SE-MVP-E03` / `SE-MVP-E05` / `SE-MVP-S18`):**
  - Mount `solaraecho` router in `backend/app/api/router.py` under `/api/v1`.
  - Add `radio_atlas_solaraecho_enabled` feature flag in `backend/app/config.py` if gated
    rollout/rollback is desired.
  - Add `backend/app/solaraecho/**` to `radio-atlas-ingestion.buildFilter.ignoredPaths` in
    `render.yaml` and verify `tests/unit/ingestion/test_worker_imports.py` passes.
  - Add `src/solaraecho/**` and `src/api/solaraecho.ts` to `frontend/package.json` `test:ci`.

---

## Related Requirements

- `SE-MVP-E01` (#1): Foundation and contracts
- `SE-MVP-S01` (#2): Audit existing Radio Atlas integration points
- `SE-MVP-S02` (#3): Define prediction schemas
- `SE-MVP-S03` (#4): Implement model protocol and registry
- Source roadmap story: `SE-001`

---

## Related Documents

- `SolaraEcho_MVP_Brief.md`
- `SolaraEcho_MVP_Backlog.json`
- `SolaraEcho_Development_Roadmap.pdf`
- `solaranoir/radio-atlas`: `coding_standards.md`, `backend/pyproject.toml`,
  `backend/app/main.py`, `backend/app/api/router.py`, `backend/app/api/errors.py`,
  `backend/app/config.py`, `backend/app/forecast/base.py`, `backend/app/forecast/models.py`,
  `frontend/src/appView.ts`, `frontend/src/AppNav.tsx`, `frontend/package.json`,
  `render.yaml`, `.github/workflows/ci.yml`, `.github/workflows/frontend.yml`

---

## Review Notes

- Re-verify `solaranoir/radio-atlas` `main` before merging SolaraEcho into Radio Atlas in
  case new ADRs (`ADR-012+`), new API routes, or frontend routing changes land after commit
  `da1a72a`.
- Owner approval is required before adding `geographiclib` or `hypothesis` to
  `backend/pyproject.toml`.

---

## Decision History

| Date | Change |
| --- | --- |
| 2026-12-20 | Initial Radio Atlas integration audit and convention alignment (`SE-MVP-S01`, #2) |
