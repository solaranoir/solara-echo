# SolaraEcho

**Terrestrial propagation intelligence for Radio Atlas**

SolaraEcho is a planned scientific computing module for predicting radio path loss and theoretical received power. It combines established propagation equations, reproducible experiments and eventually measurement-driven model refinement to help investigate where radio signals may travel and why predictions differ from observations.

> **Status:** Planning / proposed v0.1 milestone. Features below are targets, not claims of completed implementation.

## v0.1 — Terrestrial Propagation Laboratory

The reduced-scope MVP establishes a testable analytical engine within Radio Atlas before introducing terrain, calibrated measurements or machine learning.

- Free-space path loss (FSPL) and configurable log-distance models.
- WGS84 geodesic distance (proposed), explicit link budgets and canonical units.
- Versioned model registry, prediction service and model-discovery API.
- Independent analytical fixtures and evaluation metrics (MAE, RMSE and signed bias).
- Minimal Radio Atlas interface for prediction inputs, results and geometric path visualization.
- Stateless operation without new databases, GPU infrastructure or external datasets.

### Example experiment

For a 5 W transmitter at 146.52 MHz, separated from a receiver by 5 km, with zero antenna gains and additional losses:

| Quantity | Analytical result |
|---|---:|
| Transmit power | 36.99 dBm |
| Free-space path loss | 89.75 dB |
| Ideal received power | −52.76 dBm |

Values are illustrative, using the speed-of-light form of FSPL. They do not establish real-world reachability.

## Scientific foundations

```text
FSPL = 20 log10(4πdf/c)
PL(d) = PL(d0) + 10n log10(d/d0) + Xσ
Pr = Pt + Gt + Gr − PL − additional_losses
```

Use meters, hertz, dBm, dBi and dB internally. Log-distance parameters must be explicit; shadowing is zero by default, with optional reproducible seeded realizations. FSPL assumes ideal unobstructed far-field propagation. A geodesic connecting line is not a simulated ray trajectory. Model input limits do not establish empirical accuracy.

## Proposed architecture

```text
Radio Atlas UI → FastAPI routes → prediction service
                                  ├── model registry
                                  ├── propagation models
                                  └── geodesy / units / link budget
Independent evaluation harness → scientific core
```

The proposed module boundaries are `backend/app/solaraecho/`, `backend/tests/solaraecho/` and `frontend/src/features/solaraecho/`. Reuse existing repository conventions after audit. Proposed endpoints under the existing API prefix: `GET /solaraecho/models` and `POST /solaraecho/predict`.

## Development roadmap

| Phase | Scope | v0.1 treatment |
|---|---|---|
| 1 | Foundation and contracts | Core scope |
| 2 | Physics-based MVP | Partial; terrain deferred |
| 3 | Real-world data pipeline | Evaluation scaffolding |
| 4 | Urban and indoor modeling | Deferred |
| 5 | ML-assisted prediction | Deferred |
| 6 | Visualization and experiments | Minimal UI pulled forward |
| 7 | Operational readiness | Basic release checks |

The proposed v0.1 estimate is 10–17 focused developer-days, subject to repository audit. The original roadmap estimates 12–20 focused developer-weeks for the broader project.

## Getting started

1. Review the roadmap, MVP brief, backlog and agent reference listed below.
2. Audit the Radio Atlas repository for existing dependencies, routes, map components, CI and deployment conventions.
3. Obtain approval of the scientific and architectural design freeze.
4. Execute the backlog in dependency order, with independent verification of scientific calculations.
5. Use the parent repository's documented setup and test commands. Exact commands are not specified here because the current implementation has not been audited.

Expected tooling: Python, FastAPI, Pydantic, pytest and existing lint/type-check tooling; GeographicLib and Hypothesis are proposed additions subject to approval.

## Quality and release criteria

- Independently calculated fixtures and mathematical invariants pass.
- Invalid/nonfinite inputs and unsupported models fail explicitly.
- Responses include model version, parameters, units, assumptions and warnings.
- End-to-end prediction workflow and existing CI/smoke tests pass.
- No claim of empirical accuracy before calibrated observations and independent spatial holdouts exist.

## Scope boundaries

No HF skywave prediction, terrain clearance, coverage guarantees, AoA inference, ray tracing, ML or prediction persistence in v0.1. Future SolaraSignal detection summaries may support research, but are not automatically calibrated path-loss observations.

## Project documentation

Locate these planning artifacts in the project documentation directory (final paths to be reconciled with the repository):

- `SolaraEcho_Development_Roadmap.pdf`
- `SolaraEcho_MVP_Brief.md`
- `SolaraEcho_MVP_Backlog.json`
- `SolaraEcho_MVP_Agent_Reference.md`

## References

- [ITU-R P.525 — Free-space attenuation](https://www.itu.int/rec/R-REC-P.525/en)
- [Algorithms for Geodesics — Karney](https://doi.org/10.1007/s00190-012-0578-z)
- [ITU-R P.1812 — Terrestrial propagation (future)](https://www.itu.int/rec/R-REC-P.1812/en)
- [ITU-R P.1238 — Indoor propagation (future)](https://www.itu.int/rec/R-REC-P.1238/en)
- [Sionna RT (future)](https://nvlabs.github.io/sionna/rt/index.html)

## Contributing and licensing

Link changes to backlog story IDs, document assumptions and provide acceptance evidence. Scope expansion and production deployment require owner approval. Follow Radio Atlas contribution and licensing policies; no independent license is asserted here.
