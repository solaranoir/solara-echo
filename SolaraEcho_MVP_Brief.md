# SolaraEcho v0.1
## Terrestrial Propagation Laboratory | Project brief

**Parent project:** Radio Atlas  
**Roadmap baseline:** SolaraEcho Development Roadmap, October 2026  
**Status:** Proposed reduced-scope milestone  
**Planning estimate:** 10–17 focused developer-days, subject to integration audit and review overhead

## 1. Executive summary

SolaraEcho v0.1 establishes a modular terrestrial propagation prediction capability inside Radio Atlas. It delivers an analytical free-space model, a configurable log-distance model, a link-budget calculator, a versioned API, a reproducible evaluation harness and a minimal user interface. The goal is to establish trustworthy software and scientific contracts before introducing expensive or data-dependent modeling.

This release validates mathematical implementation, not real-world propagation accuracy. It is not an HF skywave predictor, coverage planner or ray tracer.

## 2. User experience and deliverables

A user supplies transmitter and receiver coordinates, frequency, transmit power, antenna gains, additional losses and a model selection. The system calculates geometric distance, predicted path loss and theoretical received power. Results include units, model version, assumptions and warnings. A map, if supported by the existing frontend, displays endpoints and a geometric connecting line rather than a simulated RF trajectory.

The deliverables are a pluggable model registry, two analytical models, a shared prediction service, prediction and discovery endpoints, fixture-based evaluation, a basic Radio Atlas interface, regression tests and release documentation.

## 3. Scientific and architectural design

Free-space path loss: L = 32.44 + 20 log10(d_km) + 20 log10(f_MHz). This assumes unobstructed far-field propagation; it does not account for terrain or the ionosphere.

Log-distance model: L(d) = L(d0) + 10n log10(d/d0) + X. Reference loss, reference distance and exponent are explicit parameters. X defaults to zero; optional seeded shadowing supports reproducible experiments. Parameters are assumptions, not fitted environmental properties.

Link budget: Pr_dBm = Pt_dBm + Gt_dBi + Gr_dBi − L_dB − additional_losses_dB. A 5 W transmitter at 146.52 MHz over 5 km with zero gains and additional losses produces approximately 89.74 dB free-space loss and −52.75 dBm ideal received power.

Keep the feature within the existing Radio Atlas modular monolith, following the original proposed backend/app/solaraecho and frontend/src/features/solaraecho boundaries where compatible. The first story audits the actual repository. No new database, worker, GPU or external data service is required for this milestone. Existing API, CI and deployment conventions take precedence over speculative file layouts.

## 4. Roadmap alignment

| Original phase | v0.1 treatment | Remaining work |
|---|---|---|
| 1. Foundation and contracts | Core scope: schemas, protocol, registry, validation and ADRs | Expand contracts as new environments require |
| 2. Physics-based MVP | Partial: FSPL, log-distance, link budget and API | Terrain-profile adapter and expanded applicability checks |
| 3. Real-world data pipeline | Evaluation scaffolding only | Calibrated observations, provenance, imports, quality filters and spatial holdouts |
| 4. Urban and indoor modeling | Deferred | Environment-specific models, materials, Sionna RT and validation scenes |
| 5. ML-assisted prediction | Deferred | Residual corrections, uncertainty calibration and held-out comparisons |
| 6. Visualization and experiments | Small vertical slice: inputs, results and geometric path | Coverage maps, observed overlays, batch jobs and saved experiments |
| 7. Operational readiness | Basic CI, smoke tests and rollback notes | Benchmarking, workers, monitoring, drift and extraction decisions |

The original first-sprint stories SE-001 through SE-007 remain the traceability anchors. The companion JSON subdivides them into six epics and eighteen stories. The UI is deliberately pulled forward from Phase 6 to make the first release demonstrable. Completing v0.1 does not close all of original Phase 2.

## 5. Agent coordination

The coordinator creates issues using stable IDs, records dependencies, assigns ready stories, checks acceptance evidence and prevents duplicate issues. Architecture agent audits conventions and owns contracts. Backend physics agent implements analytical models and service. Backend API agent owns route integration. Quality/evaluation agent independently verifies fixtures, metrics and regressions. Frontend agent owns user workflow and visualization. Release/documentation agent consolidates evidence and handoff. Roles are proposed responsibilities, not a requirement for six separate agents.

Use story-level dependencies as the execution graph; epic dependencies summarize gates. Independent work may proceed in parallel where file ownership is disjoint. Each PR links its story ID, tests and acceptance evidence. Blocked stories record the missing dependency and affected work. Owner approval is required for scope expansion and production deployment.

## 6. Release gates

- Both models reproduce independently calculated fixtures within documented tolerances.
- Invalid units, nonfinite values, unsupported models and invalid distances fail predictably.
- Prediction and discovery APIs expose versioned contracts and assumptions.
- MAE, RMSE and signed bias are tested on known residuals; fixture results are labeled synthetic.
- A complete frontend-to-API prediction succeeds, with errors and limitations visible.
- Existing required CI checks and smoke tests pass; documentation and rollback approach are reviewed.

No universal real-world accuracy target is imposed before calibrated observations exist. Do not report AoA, coverage, terrain clearance, HF reachability or empirical confidence intervals from these analytical baselines.

## 7. Next milestone

Complete the deferred terrain-profile work from Phase 2, then move into Phase 3 calibrated observation collection. Use documented measurement conditions, antenna and receiver metadata and independent spatial holdouts to evaluate predictions. Only proceed to ray tracing or ML when evidence supports the additional complexity. Future SolaraSignal observations may be integrated through validated summaries, but detection events alone are not calibrated path-loss measurements.

## 8. Assumptions and risks

The current repository has not been audited for this brief. Existing map components, routing and deployment workflows may differ from the proposal. The schedule is a planning estimate, not a commitment. The largest near-term risks are incorrect unit semantics, misleading presentation of theoretical predictions, and scope creep into terrain or HF modeling. The backlog addresses these with explicit contracts, independent fixtures and visible applicability warnings.

**Source:** SolaraEcho Development Roadmap (October 2026), pp. 1–4. The reduced scope, agent roles, release gates and sequencing are proposed refinements, not claims of already implemented functionality.
