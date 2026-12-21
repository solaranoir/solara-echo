# SolaraEcho v0.1 — Agent Development Reference

**Status:** Proposed planning baseline; owner approval and repository audit required.  
**Scope:** Terrestrial Propagation Laboratory within Radio Atlas.  
**Companion files:** `SolaraEcho_MVP_Brief.md`, `SolaraEcho_MVP_Backlog.json`, `SolaraEcho_Development_Roadmap.pdf`.

## 1. Mission and scope

Deliver a stateless, reproducible point-to-point terrestrial propagation calculator with FSPL, log-distance path loss, link budgets, model discovery, prediction API, a minimal map-based interface and independent analytical verification. This is a software verification milestone, not a claim of empirical propagation accuracy.

Complete core Phase 1 and a subset of Phase 2; establish Phase 3 evaluation scaffolding, pull forward a minimal Phase 6 interface and basic Phase 7 release checks. Defer terrain, calibrated observations, urban/indoor modeling, ray tracing, ML, heatmaps, saved experiments and advanced operations. HF skywave is unsupported; do not use PSK Reporter FT8 observations to validate this terrestrial baseline.

## 2. Resource and dependency plan

| Resource | Status / use |
|---|---|
| Existing development computer, GitHub and CI | Required |
| Radio Atlas FastAPI backend and frontend | Reuse existing integration patterns |
| Existing hosting | Reuse subject to capacity audit |
| PostgreSQL and Redis | No new requirement; no prediction persistence or queue |
| GPU, SDR, terrain data, RF hardware | Not required for MVP |
| Python math, typing | Core implementation |
| Pydantic, FastAPI, pytest, Ruff, mypy/Pyright | Reuse existing versions and conventions |
| GeographicLib | Proposed WGS84 geodesic dependency; approve after audit |
| Hypothesis | Recommended for property tests |
| NumPy, dataclasses | Optional; justify before introducing |

Incremental infrastructure target: $0, conditional on existing capacity; agent usage and developer time are excluded. Do not introduce PyTorch, TensorFlow, Sionna RT, GDAL, new databases or services without owner approval. Pin approved dependencies using the existing lockfile workflow.

## 3. Proposed scientific design freeze

| Decision | Proposed baseline |
|---|---|
| Intended frequency range | 30 MHz–3 GHz; model-specific applicability is separate |
| Demonstration bands | 2m and 70cm |
| Geometry | WGS84 shortest surface geodesic; not actual ray length |
| Canonical units | Hz, m, dBm, dBi, dB |
| Models | FSPL and log-distance |
| Shadowing | Optional explicit sigma and seed; deterministic default |
| Persistence | None by default |
| Uncertainty | Explicit assumptions; no unvalidated confidence intervals |
| Unsupported | Terrain, obstructions, atmospheric corrections, HF skywave, AoA, coverage guarantees |

### Equations and semantics

- FSPL(dB) = 20 log10(4πdf/c), where d is meters, f is Hz and c = 299792458 m/s. Equivalent: 32.447783 + 20 log10(d_km) + 20 log10(f_MHz).
- Log-distance loss = PL(d0) + 10n log10(d/d0) + Xσ. Require positive reference distance and exponent, nonnegative sigma; reject d < d0 unless an explicitly approved alternative policy exists. Xσ is zero by default; optional seeded normal realization in dB is not a confidence interval.
- Received power (dBm) = TX power (dBm) + TX gain (dBi) + RX gain (dBi) − path loss (dB) − additional system losses (dB).
- Power conversion: dBm = 10 log10(1000 × watts). Reject nonpositive or nonfinite watts, frequencies and distances. Reject nonfinite inputs throughout. Negative dBm and negative antenna gains are valid.
- FSPL assumes ideal unobstructed far-field propagation; coordinates alone cannot establish line of sight or far-field validity. Report those limitations rather than claiming reachability. Model input limits are not validated accuracy limits.
- Preserve full calculation precision internally; round for display only. Return model ID/version, parameters, units, assumptions and warnings. Do not silently clamp invalid inputs or invent unsupported metrics.

## 4. Architecture and contracts

Use a modular monolith. Frontend → FastAPI routes → prediction service → model registry / physics functions / link budget. Keep scientific functions independent of HTTP, database and UI. Evaluation harness calls the core independently. Reuse existing routing, authentication, error envelope, map components and CI conventions after audit.

Proposed routes: `GET /solaraecho/models`, `POST /solaraecho/predict` under the existing API prefix. Model discovery returns versions, supported parameters, applicability and output capabilities. Prediction request contains TX/RX coordinates, frequency, TX power, gains, losses, model ID and model parameters. Response contains distance, path loss, received power, model version, assumptions and warnings. Validate coordinates and units; reject identical endpoints and unsupported model parameters. Final field names and error status conventions must be approved against existing API patterns. Do not log raw coordinates by default.

```text
backend/app/api/routes/solaraecho.py
backend/app/solaraecho/
  schemas/  models/  physics/  evaluation/  service.py
backend/tests/solaraecho/
  unit/  integration/  property/  fixtures/
frontend/src/features/solaraecho/
docs/solaraecho/
  architecture/adr/
  research/references/
  milestones/v0.1/
  testing/
  operations/
```

Proposed ADRs (draft until approved):
1. Modular monolith; 2. Stateless predictions; 3. Canonical units and precision; 4. Model protocol and registry; 5. Applicability and unsupported inputs; 6. Deterministic/stochastic behavior; 7. Geodesy; 8. Model versioning; 9. Verification versus validation; 10. Frontend integration; 11. Errors and observability; 12. Service extraction criteria.

## 5. Repository planning inventory

| Document | Priority | Purpose |
|---|---|---|
| MVP_BRIEF.md / MVP_BACKLOG.json | Existing | Scope and executable stories |
| SCIENTIFIC_SPECIFICATION.md | P0 | Equations, applicability, assumptions |
| ARCHITECTURE.md / MODEL_CONTRACT.md / API_CONTRACT.md | P0 | Boundaries and interfaces |
| AGENTS.md / DESIGN_FREEZE.md | P0 | Roles, constraints, approved decisions |
| TEST_STRATEGY.md / ACCEPTANCE_CRITERIA.md | P0 | Verification and release gates |
| RESEARCH_INDEX.md | P0 | References, revisions, implementation relevance |
| DATA_DICTIONARY.md / RISK_REGISTER.md | P1 | Semantics and mitigations |
| FRONTEND_SPECIFICATION.md | P1 | Form, map, results, error states |
| DEPLOYMENT_PLAN.md / TRACEABILITY_MATRIX.md | P1 | Rollout, rollback, roadmap/story/test links |
| FIELD_EXPERIMENT_PLAN.md | P2 | Next-phase measurement preparation |

This consolidated reference is a starting point for these documents, not a claim that each has been separately finalized. Store milestone files under `docs/solaraecho/milestones/v0.1/`; preserve existing repository conventions and root AGENTS.md instructions.

## 6. Research index

Active references (verify revision/edition and applicability before implementation):

- ITU-R P.525, Calculation of free-space attenuation: https://www.itu.int/rec/R-REC-P.525/en — FSPL reference.
- Theodore S. Rappaport, *Wireless Communications: Principles and Practice* — log-distance, shadowing and link budgets.
- Charles F. F. Karney, *Algorithms for geodesics*, https://doi.org/10.1007/s00190-012-0578-z — WGS84 geodesic computation.
- *ARRL Handbook for Radio Communications* — practical RF units, antenna gains and losses.

Future references: ITU-R P.1812 (https://www.itu.int/rec/R-REC-P.1812/en), P.526 (https://www.itu.int/rec/R-REC-P.526/en), P.1238 (https://www.itu.int/rec/R-REC-P.1238/en), and Sionna RT (https://nvlabs.github.io/sionna/rt/index.html). These are proposed references, not freshly verified literature. Store citation metadata and lawful copies only; record revision, access date, applicable sections and associated stories.

## 7. Verification strategy

Verification asks whether equations are implemented correctly; validation asks whether predictions match reality. Only analytical verification is a v0.1 release requirement. Use independent known-answer fixtures, property tests, unit/contract tests, integration tests and frontend E2E tests. Never calculate expected values exclusively with the production function under test.

| Fixture | Expected result |
|---|---|
| 100 MHz, 1 km | 72.45 dB FSPL |
| 146.52 MHz, 5 km | 89.75 dB FSPL (rounded) |
| 446 MHz, 1 km | 85.43 dB FSPL |
| 146.52 MHz, 5 km, 5 W, zero gains/losses | −52.76 dBm received power (rounded) |
| Double distance or frequency | +6.0206 dB loss |
| Double TX power | +3.0103 dB received power |
| +3 dBi gain / +3 dB system loss | +3 / −3 dB received power |
| n=2, equivalent FSPL reference, zero shadowing | FSPL scaling |
| Same seed and parameters | Reproducible shadowing within documented implementation version |
| Zero distance, negative frequency, NaN/Inf | Validation failure |
| Reversed coordinates / antimeridian | Symmetric distance / shortest geodesic |

Proposed tolerance for rounded reference values: ±0.02 dB; use tighter tolerances for full-precision independent fixtures. Document fixture provenance. Evaluation harness reports MAE, RMSE and bias in dB with sample count and dataset provenance; analytical fixtures must not be presented as field validation. Test missing/unknown models, invalid parameters, API schema consistency, map rendering, loading/error states and visible model limitations.

## 8. Agent coordination and execution

The owner approves scope, design freeze and release. Coordinator reads companion backlog, audits dependencies, creates issues idempotently by stable ID, assigns only unblocked stories, and records acceptance evidence. Do not create duplicate tickets or invent completed work. Architecture agent owns contracts; scientific agent owns equations; backend agent owns service/API; frontend agent owns UI; verification agent independently reviews scientific and integration tests; release agent owns CI, docs and rollout. Roles may be combined, but independent verification is preferred.

Limit concurrency to two or three streams initially. Each handoff includes story ID, branch/PR, changed files, tests and results, assumptions, blockers and outstanding decisions. Contract changes require coordination before dependent work proceeds. No unapproved scope or dependency changes. Escalate scientific ambiguities rather than silently choosing defaults.

| Wave | Focused days | Work |
|---|---|---|
| 0 | 1–2 | Audit, design freeze, contracts, ADRs |
| 1 | 3–5 | Physics, units, geodesy, independent fixtures |
| 2 | 6–8 | Registry, service, API, evaluation |
| 3 | 9–12 | Form, map, results, limitations |
| 4 | 13–15 | Regression, documentation, release |

Planning estimate 10–17 focused developer-days; waves illustrative, not guaranteed. Use actual story dependencies from the JSON backlog rather than treating dates as hard dependencies.

## 9. Risk register

| Risk | Severity | Mitigation |
|---|---|---|
| dB/dBm or dBi confusion | High | Explicit units and conversion tests |
| Theoretical results mistaken for coverage | High | Persistent limitations and no reachability claims |
| HF skywave misuse | High | Applicability checks and non-goals |
| Scope creep / premature ML | High | Owner-approved design freeze |
| Circular verification | High | Independent reference fixtures |
| Database growth | Medium | Stateless architecture |
| Dependency bloat | Medium | Approval and lockfile review |
| Contract drift | Medium | OpenAPI and integration tests |
| Unrealistic shadowing | Medium | Explicit parameters, seed and provenance |
| Hosting capacity unknown | Medium | Audit and smoke tests before rollout |

## 10. Release checklist and rollout

- [ ] Repository audit and design decisions approved.
- [ ] Scientific equations independently verified; units and applicability documented.
- [ ] FSPL/log-distance, link budget, model discovery and prediction API operational.
- [ ] Analytical, property, contract, integration and E2E tests passing.
- [ ] Frontend displays assumptions and limitations; no misleading coverage claims.
- [ ] No new mandatory infrastructure or unapproved dependencies.
- [ ] Documentation and roadmap/story/test traceability complete.
- [ ] Existing CI and deployment smoke tests pass; rollback procedure tested or documented.
- [ ] Owner approves release.

Use existing deployment pipeline and feature flag if available. Smoke-test model discovery, known-answer prediction and frontend workflow. Observe errors and latency using existing telemetry; do not introduce a new monitoring service. Roll back via existing release mechanism or disable feature if supported. Do not deploy autonomously without owner authorization.

## 11. Future field research (not MVP requirements)

Potential resources: 2m/70cm radios, known antennas and heights, RF power meter, calibrated receiver, GPS coordinates, attenuators/dummy load, field logging and environmental metadata. Record observation time, TX/RX locations, frequency, verified power, antenna gains/heights, cable losses, receiver calibration, measurement uncertainty, environment and provenance. Ordinary S-meter readings are not automatically calibrated dBm. Use controlled, lawful experiments and independent spatial holdouts in Phase 3. Keep HF PSK Reporter observations separate from terrestrial validation.

## 12. Outstanding decisions and first agent action

Audit the actual Radio Atlas codebase before implementation: dependency versions, API conventions, frontend mapping components, CI, authentication, feature flags, deployment and capacity. Confirm supported frequency/distance policy, log-distance defaults, seed semantics, geodesic library, error contracts and test tolerances with the owner. Record approvals in ADRs and reconcile with the backlog. No repository audit, issue creation, external reference verification or deployment has been performed in preparing this reference.

**First instruction to coordinator:** Read this reference, the milestone brief, backlog JSON and original roadmap. Produce an audit and decision-gap report; propose any necessary backlog amendments; obtain approval before implementation. Preserve the reduced scope and distinguish analytical correctness from empirical accuracy throughout.
