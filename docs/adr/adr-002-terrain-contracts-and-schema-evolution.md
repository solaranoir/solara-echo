# ADR-002: Terrain Profile Contracts, Backward-Compatible Schema Evolution, and Optional-Metric Activation

- **Status:** Accepted
- **Date:** 2026-12-22
- **Story:** `SE-P2-S01` (#42), Epic `SE-P2-E01` (#32)
- **Supersedes / Extends:** Extends [ADR-001](adr-001-radio-atlas-integration-audit.md)

---

## 1. Context

SolaraEcho v0.1 shipped a strictly stateless point-to-point terrestrial propagation API
(`schema_version = "0.1"`) with two analytical baselines (`fspl`, `log_distance`), WGS84
geodesic distance, link budget, and five declared `unsupported_metrics` — including
`terrain_clearance_m`.

Completing Phase 2 (`SE-P2-E01`) introduces optional TX/RX antenna heights above ground,
terrestrial terrain elevation profiles with explicit provenance metadata, and first
Fresnel-zone clearance evaluation without breaking any existing v0.1 API consumers, tests,
or the Radio Atlas Observatory frontend (`frontend/src/api/solaraecho.ts`).

---

## 2. Decisions

### 2.1 Additive Schema Evolution Within `schema_version = "0.1"`

1. **Additive optional fields keep `schema_version = "0.1"`:**
   - Adding optional request fields with `None` defaults (`transmitter.antenna_height_m`,
     `receiver.antenna_height_m`, `terrain`) and optional response fields defaulting to `None`
     (`terrain_clearance_m`, `fresnel_clearance`) or additive `UnitSemantics` keys
     (`antenna_height_m`, `elevation_m`, `terrain_clearance_m`) is strictly backward
     compatible.
   - Existing v0.1 payloads remain valid with zero breaking changes, and existing clients
     asserting `schema_version == "0.1"` continue functioning uninterrupted.
2. **When `schema_version` MUST bump (`"0.2"` / `"1.0"`):**
   - Renaming or removing any field, changing units of an existing field, tightening
     validation on previously accepted values, or changing required response semantics
     requires incrementing `schema_version` and documenting a migration path.

### 2.2 Physical Unit Contracts and Validation Bounds

All terrain and antenna height quantities use SI meters (`m`) on WGS84 horizontal
coordinates (`EPSG:4326`), forbidding `extra` keys, `bool` values, and non-finite floats:

| Field | Unit | Valid Domain | Rationale |
| --- | --- | --- | --- |
| `transmitter.antenna_height_m`, `receiver.antenna_height_m` | `m` (AGL) | `[0.0, 50_000.0]` or `null` | Ground-mounted (`0 m`) through stratospheric platforms; rejects negative or unphysical heights. |
| `TerrainElevationSample.distance_m` | `m` | `>= 0.0`, strictly increasing from `0.0` | Distance from TX along WGS84 geodesic path. |
| `TerrainElevationSample.elevation_m` | `m` (vertical datum) | `[-500.0, 10_000.0]` | Covers all Earth terrestrial elevations (Dead Sea ~`-430 m` through Everest ~`8,849 m`). |
| `effective_earth_radius_factor` (`k`) | dimensionless | `(0.0, 10.0]`, default `4/3` | Standard atmosphere refractivity (`k = 4/3`), supporting sub-/super-refraction studies. |
| `TerrainProfileConfig.sample_count` | count | integer `[2, 2049]`, default `65` | Bounds memory and latency for offline provider sampling while forbidding booleans. |

Every `TerrainProfile` and `FresnelClearance` MUST carry `TerrainSourceProvenance`
(`source_id`, `source_kind`, `vertical_datum`, `horizontal_datum = "WGS84"`, optional
`resolution_m`, `license`, and `notes`) so elevation origin and vertical datum are never
implicit.

### 2.3 Optional-Metric Activation Rules

SolaraEcho never fabricates unsupported metrics and never advertises a metric as both
populated and unsupported:

1. **Terrain absent or unavailable (`fresnel_clearance is None`):**
   - `PredictionResponse.terrain_clearance_m` MUST be `None`.
   - `terrain_clearance_m` MUST remain listed in `PredictionResponse.unsupported_metrics`
     with `supported = False`.
   - If a requested `TerrainProvider` lacks tile coverage for the path, prediction degrades
     gracefully: the analytical model still succeeds, a structured warning is emitted, and
     `terrain_clearance_m` remains `None` and unsupported.
2. **Verified terrain profile evaluated (`fresnel_clearance is not None`):**
   - `PredictionResponse.terrain_clearance_m` MUST equal
     `fresnel_clearance.min_clearance_m` (enforced by Pydantic model validator).
   - `terrain_clearance_m` MUST be removed from `PredictionResponse.unsupported_metrics`
     using `unsupported_metrics_without(...)`.
   - Other unmodeled metrics (`angle_of_arrival_deg`, `coverage_probability`,
     `hf_skywave_reachability`, `empirical_confidence_interval_db`) remain listed as
     `supported = False`.
3. **Model capability honesty:**
   - Analytical baselines (`fspl`, `log_distance`) keep `supports_terrain = False` on
     `ModelCapabilities` because they do **not** add terrain diffraction loss to
     `path_loss_db`; terrain clearance is a path-geometry diagnostic and applicability check
     evaluated alongside the analytical baseline.

---

## 3. Consequences

- **Positive:** Zero regressions for v0.1 tests, evaluation fixtures, and Observatory UI;
  clean separation between analytical path loss and terrain-profile clearance diagnostics;
  reusable optional-metric activation rule ready for Phase 4 (`angle_of_arrival_deg`) and
  Phase 5 (`empirical_confidence_interval_db`).
- **Trade-off:** Callers must pass `terrain` explicitly (either an inline `TerrainProfile`
  or a registered offline `provider_id`) to activate `terrain_clearance_m`, keeping default
  requests 100% stateless and zero-I/O.
