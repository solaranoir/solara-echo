# SolaraEcho Contracts and Unit Semantics (v0.1)

**Stories:** `SE-MVP-S02` (#3), `SE-MVP-S03` (#4)  
**Epic:** `SE-MVP-E01` (#1) Foundation and contracts  
**Schema Version:** `0.1`  
**Module:** `backend/app/solaraecho/`

---

## 1. Purpose

This document specifies the canonical data contracts, physical unit semantics, validation
rules, versioned response guarantees, and unsupported-metric declarations for SolaraEcho
v0.1 (*Terrestrial Propagation Laboratory*).

All domain contracts are pure, immutable Pydantic v2 models (`frozen=True`, `extra="forbid"`,
`allow_inf_nan=False`) with zero runtime dependency on FastAPI, SQLAlchemy, or database
configuration (ADR-001).

---

## 2. Canonical Unit Semantics and Sign Conventions

| Quantity | Field(s) | Unit | Domain / Constraints | Semantics |
| --- | --- | --- | --- | --- |
| Geodetic latitude | `latitude` | WGS84 decimal degrees | Finite, `[-90.0, 90.0]` | North positive, South negative |
| Geodetic longitude | `longitude` | WGS84 decimal degrees | Finite, `[-180.0, 180.0]` | East positive, West negative; `±180.0` treated as the same meridian |
| External carrier frequency | `frequency_mhz` | `MHz` | Finite, `> 0` | Public API/request unit; `frequency_hz = frequency_mhz * 1e6` |
| Internal carrier frequency | `frequency_hz` | `Hz` | Finite, `> 0` | Canonical SI unit passed to `PropagationModel` |
| Internal path separation | `distance_m` | `m` | Finite, `> 0` | Canonical SI surface distance passed to `PropagationModel` |
| External path separation | `distance_km` | `km` | Finite, `> 0` | Reported alongside `distance_m`; `distance_m = distance_km * 1e3` |
| Transmit power | `transmitter.power_dbm`, `tx_power_dbm` | `dBm` | Finite (any sign) | Output power relative to 1 mW (e.g., 5 W ≈ `36.99 dBm`, 0.1 mW = `-10.0 dBm`) |
| Antenna gains | `transmitter.antenna_gain_dbi`, `receiver.antenna_gain_dbi` | `dBi` | Finite (any sign), default `0.0` | Gain relative to an isotropic radiator; negative values represent sub-isotropic antennas |
| Additional losses | `additional_losses_db` | `dB` | Finite, `>= 0.0`, default `0.0` | Non-negative feedline, connector, filter, or miscellaneous attenuation subtracted in the link budget |
| Propagation path loss | `path_loss_db` | `dB` | Finite | Positive values represent attenuation subtracted in the link budget |
| Theoretical received power | `received_power_dbm` | `dBm` | Finite | Theoretical isotropic/matched power at receiver terminals |

### Link-Budget Sign Convention

Every `LinkBudgetSummary` and `PredictionResponse` enforces the exact sign convention:

```text
received_power_dbm =
    tx_power_dbm
    + tx_antenna_gain_dbi
    + rx_antenna_gain_dbi
    - path_loss_db
    - additional_losses_db
```

Constructing a `LinkBudgetSummary` whose `received_power_dbm` disagrees with this equation
fails validation immediately.

---

## 3. Input Validation Guarantees

1. **Finiteness and type strictness:**
   - `NaN`, `+Inf`, and `-Inf` are rejected on all numeric fields and inside
     `model_parameters` / `parameters_used`.
   - Python booleans (`True` / `False`) are explicitly rejected on numeric fields so they
     never silently coerce to `1.0` or `0.0`.
   - Undeclared extra fields are rejected (`extra="forbid"`).
2. **Coordinate ranges and non-zero separation:**
   - `latitude` outside `[-90, 90]` and `longitude` outside `[-180, 180]` are rejected.
   - Coincident TX/RX endpoints are rejected at schema validation time, including:
     - exact identical `(lat, lon)` pairs,
     - identical poles `(±90, lon1)` and `(±90, lon2)` with differing longitudes, and
     - identical latitude across the antimeridian seam `(lat, -180)` and `(lat, +180)`.
   - `PropagationPathInput.distance_m` and `PredictionResponse.distance_km` / `distance_m`
     must be strictly positive (`> 0`).
3. **Model identifier validation:**
   - `model_id` must match `^[a-z][a-z0-9_-]{0,63}$`.
   - Optional `model_version`, when provided, must be non-empty after stripping whitespace.

---

## 4. Versioned Response, Provenance, and Unsupported Metrics

Every `PredictionResponse` carries:

- `schema_version`: pinned to `"0.1"`. Breaking schema changes require incrementing the
  contract version.
- `provenance`: `"analytical_modeled"` (aligning with Radio Atlas `coding_standards.md` §14
  to separate modeled outputs from observed measurements and AI interpretations).
- `empirical_validation_status`: `"unvalidated_analytical_baseline"`, making clear that v0.1
  outputs validate mathematical implementation rather than real-world field accuracy.
- `units`: machine-readable `UnitSemantics` map.
- `assumptions`: non-empty tuple of explicit physical/mathematical assumptions.
- `warnings`: tuple of non-fatal applicability advisories.
- `unsupported_metrics`: explicit list of v0.1 non-goals (`supported: false` + `reason`):
  - `angle_of_arrival_deg`
  - `terrain_clearance_m`
  - `coverage_probability`
  - `hf_skywave_reachability`
  - `empirical_confidence_interval_db`

---

## 5. Model Protocol, Capabilities, Registry, and Error Semantics

Added in `SE-MVP-S03` (#4):

- `PropagationModel` (`typing.Protocol`, `@runtime_checkable`) defines:
  - `capabilities -> ModelCapabilities`
  - `check_applicability(inputs: PropagationPathInput) -> tuple[str, ...]`
  - `predict_path_loss(inputs: PropagationPathInput) -> PathLossResult`
- `ModelRegistry` stores models keyed by `(model_id, version)`, enforces explicit default
  versions, rejects duplicate registrations (`DuplicateModelError`) and unknown models or
  versions (`UnknownModelError`), and returns deterministically sorted model IDs, versions,
  and capabilities regardless of registration order.
- Domain errors inherit from `SolaraEchoError(code, message, details)` with stable machine
  error codes (`unknown_model`, `duplicate_model`, `invalid_model_parameters`,
  `model_not_applicable`, `model_contract_violation`, `model_registry_error`) for clean
  mapping to Radio Atlas `APIError` responses in `SE-MVP-E03`.
