# SolaraEcho Architecture Decision Records (ADRs)

This directory records architectural decisions for **SolaraEcho**, following the ADR
structure and lifecycle conventions established in
[Radio Atlas (`docs/adr/`)](https://github.com/solaranoir/radio-atlas/tree/main/docs/adr).

## ADR Index

| ADR | Radio Atlas Mapping | Decision | Status | Story |
| --- | --- | --- | --- | --- |
| [ADR-001](adr-001-radio-atlas-integration-audit.md) | ADR-012 (upon integration) | Radio Atlas Integration Points, Reusable Infrastructure, and Convention Alignment | Proposed | `SE-MVP-S01` (#2) |
| [ADR-002](adr-002-terrain-contracts-and-schema-evolution.md) | ADR-013 (upon integration) | Terrain Profile Contracts, Backward-Compatible Schema Evolution, and Optional-Metric Activation | Accepted | `SE-P2-S01` (#42) |
| [ADR-003](adr-003-calibrated-observation-storage-and-manifest.md) | ADR-014 (upon integration) | Calibrated Observation Storage Layout, Provenance Separation, and Immutable Dataset Manifests | Accepted | `SE-P3-S01` (#45) |

## Lifecycle States

- **Proposed**: Under review pending design-freeze or owner approval.
- **Accepted**: Approved and in force.
- **Superseded**: Replaced by a newer ADR.
- **Deprecated**: No longer recommended.
