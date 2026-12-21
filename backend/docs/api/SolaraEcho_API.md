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

---

## 2. Point-to-Point Prediction — `POST /api/v1/solaraecho/predict`

Computes WGS84 geodesic distance, propagation path loss (`dB`), and theoretical received
power (`dBm`) using a registered model.

### Example Request (`fspl`)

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
`parameters_used`, `units`, `assumptions`, `warnings`, and `unsupported_metrics`.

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
| `422` | `validation_error` | Pydantic request schema violation (`details` list included; e.g., non-finite float, out-of-range coordinates, coincident endpoints, extra field, malformed JSON) |
| `422` | `unknown_model` | Requested `model_id` or `model_version` is not registered |
| `422` | `invalid_model_parameters` | Missing, invalid, or unexpected model-specific parameters |
| `422` | `zero_distance` | Separation distance is zero |
| `422` | `model_not_applicable` | Valid inputs outside a model's applicability bounds (e.g., `distance_m < reference_distance_m`) |
| `500` | `model_contract_violation` | Registered model violated its output contract |
| `500` | `response_validation_error` | FastAPI response schema validation failure |
