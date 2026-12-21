/**
 * Strict TypeScript contracts for SolaraEcho v0.1 frontend and API integration.
 *
 * Mirrors backend/app/solaraecho/schemas.py and backend/app/solaraecho/protocol.py
 * (SE-MVP-S02, SE-MVP-S03, SE-MVP-E03).
 */

export type SchemaVersion = "0.1";
export type ModelParameterValue = boolean | number | string;

export interface GeographicCoordinates {
  latitude: number;
  longitude: number;
}

export interface TransmitterInput {
  coordinates: GeographicCoordinates;
  power_dbm: number;
  antenna_gain_dbi: number;
}

export interface ReceiverInput {
  coordinates: GeographicCoordinates;
  antenna_gain_dbi: number;
}

export interface PredictionRequestPayload {
  schema_version: SchemaVersion;
  model_id: string;
  model_version?: string | null;
  transmitter: TransmitterInput;
  receiver: ReceiverInput;
  frequency_mhz: number;
  additional_losses_db: number;
  model_parameters: Record<string, ModelParameterValue>;
}

export interface UnsupportedMetric {
  name: string;
  supported: false;
  reason: string;
}

export interface ParameterSpec {
  name: string;
  value_type: "float" | "int" | "str" | "bool";
  unit: string | null;
  required: boolean;
  default: ModelParameterValue | null;
  description: string;
  constraints: string | null;
}

export interface ApplicabilityRange {
  min_frequency_mhz: number | null;
  max_frequency_mhz: number | null;
  min_distance_m: number | null;
  max_distance_m: number | null;
  environments: string[];
  notes: string[];
}

export interface ModelCapabilities {
  model_id: string;
  version: string;
  display_name: string;
  summary: string;
  category: "analytical_physics" | "empirical_baseline";
  deterministic_default: boolean;
  supports_seeded_stochasticity: boolean;
  supports_terrain: boolean;
  supports_aoa: boolean;
  supports_hf_skywave: boolean;
  is_empirically_calibrated: false;
  parameters: ParameterSpec[];
  applicability: ApplicabilityRange;
  assumptions: string[];
  limitations: string[];
  unsupported_metrics: UnsupportedMetric[];
}

export interface ModelDiscoveryResponse {
  schema_version: SchemaVersion;
  models: ModelCapabilities[];
}

export interface ModelReference {
  model_id: string;
  version: string;
  display_name: string;
}

export interface LinkBudgetSummary {
  tx_power_dbm: number;
  tx_antenna_gain_dbi: number;
  rx_antenna_gain_dbi: number;
  path_loss_db: number;
  additional_losses_db: number;
  received_power_dbm: number;
}

export interface UnitSemantics {
  coordinates: "WGS84 decimal degrees";
  distance_m: "m";
  distance_km: "km";
  frequency_hz: "Hz";
  frequency_mhz: "MHz";
  tx_power_dbm: "dBm";
  antenna_gain_dbi: "dBi";
  additional_losses_db: "dB";
  path_loss_db: "dB";
  received_power_dbm: "dBm";
}

export interface PredictionResponse {
  schema_version: SchemaVersion;
  provenance: "analytical_modeled";
  empirical_validation_status: "unvalidated_analytical_baseline";
  model: ModelReference;
  transmitter: TransmitterInput;
  receiver: ReceiverInput;
  frequency_mhz: number;
  frequency_hz: number;
  distance_km: number;
  distance_m: number;
  path_loss_db: number;
  received_power_dbm: number;
  link_budget: LinkBudgetSummary;
  parameters_used: Record<string, ModelParameterValue>;
  units: UnitSemantics;
  assumptions: string[];
  warnings: string[];
  unsupported_metrics: UnsupportedMetric[];
}

export interface ScenarioFormState {
  frequencyMhz: string;
  tuningStepMhz: number;
  txPowerWatts: string;
  txLatitude: string;
  txLongitude: string;
  txGainDbi: string;
  txFeedlineLossDb: string;
  rxLatitude: string;
  rxLongitude: string;
  rxGainDbi: string;
  rxFeedlineLossDb: string;
  modelId: string;
  referenceDistanceM: string;
  referenceLossDb: string;
  pathLossExponent: string;
  shadowingStdDb: string;
  randomSeed: string;
}

export type PlacementTarget = "tx" | "rx";
export type ResultTab = "overview" | "budget" | "analysis" | "details";
export type PredictionFreshness = "idle" | "loading" | "fresh" | "stale" | "error";

export interface ExperimentSnapshot {
  capturedAtIso: string;
  txFeedlineLossDb: number;
  rxFeedlineLossDb: number;
  response: PredictionResponse;
}
