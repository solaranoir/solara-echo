# SolaraEcho API Specification (v0.1)

**Epic:** `SE-MVP-E03` (#11) API integration  
**Stories:** `SE-MVP-S09` (#12), `SE-MVP-S10` (#13)  
**Prefix:** `/api/v1/solaraecho` (mounted on Radio Atlas `api_router`, ADR-001)  
**Runtime:** Stateless FastAPI routes; no database, worker, GPU, or external dataset required.

---

## 1. Model Discovery — `GET /api/v1/solaraecho/models`

Lists registered propagation models in deterministic sorted order with versions, supported
parameters (`ParameterSpec`), applicability notes, physical assumptions, limitations, and
explicitly unsupported v0.1 metrics.

### Query Parameters

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `default_only` | `bool` | `false` | Return only the active default version per `model_id`. |

### Response (`200 OK`)

Returns `ModelDiscoveryResponse`:
- `schema_version`: `"0.1"`
- `models`: sorted list of `ModelCapabilities` (`fspl@0.1.0`, `log_distance@0.1.0`)
- `terrain_providers`: sorted list of `TerrainProviderMetadata` describing registered offline
  elevation-profile providers (defaults to `fixture_flat_earth` deterministic fixture)

---

## 2. Point-to-Point Prediction — `POST /api/v1/solaraecho/predict`

Computes WGS84 geodesic distance, propagation path loss (`dB`), theoretical received
power (`dBm`), optional first Fresnel-zone terrain clearance (`m`), and unified terrestrial
applicability warnings using a registered model.

### Example Request (`fspl` — v0.1 stateless baseline)

```json
{
  "schema_version": "0.1",
  "model_id": "fspl",
  "transmitter": {
    "coordinates": { "latitude": 45.5231, "longitude": -122.6765 },
    "power_dbm": 36.9897,
    "antenna_gain_dbi": 0.0
  },
  "receiver": {
    "coordinates": { "latitude": 45.568092, "longitude": -122.6765 },
    "antenna_gain_dbi": 0.0
  },
  "frequency_mhz": 146.52,
  "additional_losses_db": 0.0,
  "model_parameters": {}
}
```

### Example Request (`fspl` with antenna heights and terrain profile — Phase 2 completion)

```json
{
  "schema_version": "0.1",
  "model_id": "fspl",
  "transmitter": {
    "coordinates": { "latitude": 45.5231, "longitude": -122.6765 },
    "power_dbm": 36.9897,
    "antenna_gain_dbi": 0.0,
    "antenna_height_m": 60.0
  },
  "receiver": {
    "coordinates": { "latitude": 45.568092, "longitude": -122.6765 },
    "antenna_gain_dbi": 0.0,
    "antenna_height_m": 60.0
  },
  "frequency_mhz": 146.52,
  "terrain": {
    "provider_id": "fixture_flat_earth",
    "sample_count": 33,
    "effective_earth_radius_factor": 1.3333333333333333
  }
}
```

Callers may alternatively pass `terrain.profile` inline (ordered `samples` starting at
`distance_m = 0.0` with `provenance` metadata) instead of `terrain.provider_id`.

### Example Request (`log_distance` with seeded shadowing)

```json
{
  "schema_version": "0.1",
  "model_id": "log_distance",
  "transmitter": {
    "coordinates": { "latitude": 45.5231, "longitude": -122.6765 },
    "power_dbm": 30.0,
    "antenna_gain_dbi": 2.0
  },
  "receiver": {
    "coordinates": { "latitude": 45.568092, "longitude": -122.6765 },
    "antenna_gain_dbi": 0.0
  },
  "frequency_mhz": 915.0,
  "additional_losses_db": 1.5,
  "model_parameters": {
    "reference_distance_m": 100.0,
    "reference_loss_db": 60.0,
    "path_loss_exponent": 3.0,
    "shadowing_std_db": 4.0,
    "random_seed": 42
  }
}
```

### Response (`200 OK`)

Returns `PredictionResponse` containing `schema_version` (`"0.1"`), `provenance`
(`"analytical_modeled"`), `empirical_validation_status`
(`"unvalidated_analytical_baseline"`), `model`, `distance_km`, `distance_m`,
`frequency_mhz`, `frequency_hz`, `path_loss_db`, `received_power_dbm`, `link_budget`,
`terrain_clearance_m` (`float | null`), `fresnel_clearance` (`FresnelClearance | null`),
`parameters_used`, `units`, `assumptions`, `warnings`, and `unsupported_metrics`.

When a verified terrain profile is evaluated, `terrain_clearance_m` and `fresnel_clearance`
are populated and `terrain_clearance_m` is removed from `unsupported_metrics`. When terrain
is omitted or elevation tiles are unavailable for the path, `terrain_clearance_m` remains
`null` and listed as `supported: false` (with an explicit advisory warning on missing tile
coverage).

---

## 3. Error Conventions (Radio Atlas Compatible)

All errors use Radio Atlas's structured error envelope (`backend/app/api/errors.py`):

```json
{
  "error": {
    "code": "unknown_model",
    "message": "Unknown propagation model 'itu_p1812'"
  }
}
```

| HTTP Status | `error.code` | Cause |
| --- | --- | --- |
| `422` | `validation_error` | Pydantic request schema violation (`details` list included; e.g., non-finite float, out-of-range coordinates or antenna heights, malformed terrain profile, extra field, malformed JSON) |
| `422` | `unknown_model` | Requested `model_id` or `model_version` is not registered |
| `422` | `unknown_terrain_provider` | Requested `terrain.provider_id` is not registered |
| `422` | `invalid_terrain_profile` | Inline `terrain.profile` total length does not match the WGS84 link distance within tolerance |
| `422` | `invalid_model_parameters` | Missing, invalid, or unexpected model-specific parameters |
| `422` | `zero_distance` | Separation distance is zero |
| `422` | `model_not_applicable` | Valid inputs outside a model's applicability bounds (e.g., `distance_m < reference_distance_m`) |
| `500` | `model_contract_violation` | Registered model violated its output contract |
| `500` | `response_validation_error` | FastAPI response schema validation failure |
