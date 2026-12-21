# SolaraEcho

**Terrestrial propagation intelligence for Radio Atlas**

SolaraEcho is a stateless scientific computing module for predicting terrestrial radio path
loss and theoretical received power. It combines established analytical propagation
equations, independent fixture verification, reproducible evaluation metrics, and a
Terrestrial Observatory interface designed for seamless integration with
[SolaraSphere: Radio Atlas](https://github.com/solaranoir/radio-atlas).

> **Status:** `v0.1 — Terrestrial Propagation Laboratory` MVP implemented (Epics
> `SE-MVP-E01` through `SE-MVP-E06`). Validates mathematical implementation against
> independent analytical fixtures; **not** empirically field-calibrated. Production
> deployment requires explicit owner approval.

## v0.1 — Terrestrial Propagation Laboratory

- **Analytical physics engine:** ITU-R P.525 Free-Space Path Loss (`fspl@0.1.0`) using exact
  SI speed of light (`c = 299,792,458 m/s`) and configurable Log-Distance baseline
  (`log_distance@0.1.0`) with deterministic mean default and reproducible seeded shadowing.
- **WGS84 geodesy & link budget:** Vincenty ellipsoidal inverse distance with antimeridian
  wrapping and near-antipodal spherical fallback, explicit `dBm` / `dBi` / `dB` link budgets,
  and `W ↔ dBm` power conversion utilities.
- **Versioned contracts & API:** Immutable Pydantic v2 schemas (`schema_version = "0.1"`),
  `PropagationModel` protocol, deterministic `ModelRegistry`, shared `PredictionService`,
  and stateless FastAPI endpoints (`GET /api/v1/solaraecho/models`,
  `POST /api/v1/solaraecho/predict`).
- **Evaluation & reliability:** Independent closed-form analytical fixture suite
  (`analytical_fixtures_v0_1.json`), MAE / RMSE / signed bias harness with empty/missing-data
  semantics and spatial holdout grouping (`geographic_group`), plus end-to-end integration
  and repeatability tests.
- **Radio Atlas Observatory interface:** React 19 + TypeScript interface under
  `frontend/src/solaraecho/` (`#/solaraecho`) built from Prototype v4 and Design Freeze v1.0
  tokens/assets, with rotary instruments, geometric coordinate path view, six-stage signal
  journey, model transparency panel, distance explorer, and A/B scenario comparison.
- **Stateless operation:** Zero new databases, workers, GPUs, SDR hardware, or external
  datasets.

### Example analytical result

For a 5 W transmitter (`36.99 dBm`) at `146.52 MHz`, separated from a receiver by `5.00 km`,
with zero antenna gains and zero additional losses:

| Quantity | Analytical result |
| --- | ---: |
| Transmit power | `36.99 dBm` |
| Free-space path loss (exact SI `c`) | `89.75 dB` |
| Ideal received power | `−52.76 dBm` |

Values validate analytical implementation only; they do not establish real-world
reachability, terrain clearance, or coverage.

## Scientific foundations

```text
FSPL  = 20 log10(4πdf/c)                 (c = 299,792,458 m/s, ITU-R P.525)
PL(d) = PL(d0) + 10n log10(d/d0) + Xσ    (d >= d0, d0 > 0, n > 0; Xσ = 0 default)
Pr    = Pt + Gt + Gr − PL − additional_losses
```

Internal core units are meters (`m`), hertz (`Hz`), `dBm`, `dBi`, and `dB`. Log-distance
parameters are explicit caller assumptions, not fitted environmental properties. A geometric
connecting line is never a simulated ray trajectory.

## Implemented architecture (Radio Atlas aligned — ADR-001)

```text
frontend/src/solaraecho/ (and src/api/solaraecho.ts)
        │  GET  /api/v1/solaraecho/models
        │  POST /api/v1/solaraecho/predict
        ▼
backend/app/api/routes/solaraecho.py → PredictionService
                                        ├── ModelRegistry & PropagationModel protocol
                                        ├── models/ (fspl, log_distance)
                                        └── geodesy (WGS84) / link_budget / schemas
backend/app/solaraecho/evaluation/   → independent analytical fixtures & MAE/RMSE/bias harness
```

## Quick start and verification commands

### Backend (`Python >=3.12`)

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -e ".[dev]" uvicorn

# Quality gates & smoke check
ruff check .
ruff format --check .
mypy .
pytest
python scripts/smoke_test.py

# Run stateless API server locally
uvicorn app.main:app --reload --port 8000
```

### Frontend (`Node 22+`)

```bash
cd frontend
npm ci

# Quality gates (85% coverage thresholds)
npm run lint
npm run build
npm run test:ci

# Run Observatory dev server locally
npm run dev
```

## Scope boundaries (v0.1)

No HF skywave prediction, terrain clearance / Fresnel modeling, coverage guarantees, AoA
inference, ray tracing, ML residual corrections, Antenna Pattern Laboratory (`DF-036`), or
prediction persistence in v0.1.

## Documentation index

- **Usage & limitations:** [docs/usage_and_scientific_limitations.md](docs/usage_and_scientific_limitations.md)
- **Release readiness & handoff:** [docs/release_readiness_v0_1.md](docs/release_readiness_v0_1.md)
- **Architecture Decision Records:** [docs/adr/README.md](docs/adr/README.md) · [ADR-001](docs/adr/adr-001-radio-atlas-integration-audit.md)
- **Backend specifications:**
  - [SolaraEcho_Contracts.md](backend/docs/architecture/SolaraEcho_Contracts.md)
  - [SolaraEcho_Physics_Engine.md](backend/docs/architecture/SolaraEcho_Physics_Engine.md)
  - [SolaraEcho_API.md](backend/docs/api/SolaraEcho_API.md)
  - [SolaraEcho_Analytical_Fixtures.md](backend/docs/architecture/SolaraEcho_Analytical_Fixtures.md)
  - [SolaraEcho_Evaluation_Harness.md](backend/docs/architecture/SolaraEcho_Evaluation_Harness.md)
- **Planning artifacts:** `SolaraEcho_Development_Roadmap.pdf`, `SolaraEcho_MVP_Brief.md`, `SolaraEcho_MVP_Backlog.json`

## References

- [ITU-R P.525 — Free-space attenuation](https://www.itu.int/rec/R-REC-P.525/en)
- [Algorithms for Geodesics — Karney](https://doi.org/10.1007/s00190-012-0578-z)
- [ITU-R P.1812 — Terrestrial propagation (future)](https://www.itu.int/rec/R-REC-P.1812/en)
- [ITU-R P.1238 — Indoor propagation (future)](https://www.itu.int/rec/R-REC-P.1238/en)
- [Sionna RT (future)](https://nvlabs.github.io/sionna/rt/index.html)

## Contributing and licensing

Link changes to backlog story IDs, document assumptions, and provide acceptance evidence.
Scope expansion and production deployment require owner approval. Follow Radio Atlas
contribution and licensing policies; no independent license is asserted here.
