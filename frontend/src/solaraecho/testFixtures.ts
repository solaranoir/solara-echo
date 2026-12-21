import type {
  ModelDiscoveryResponse,
  PredictionResponse,
  UnsupportedMetric,
} from "./types";

export const UNSUPPORTED_METRICS_FIXTURE: UnsupportedMetric[] = [
  {
    name: "angle_of_arrival_deg",
    supported: false,
    reason: "Analytical v0.1 baselines do not model directional multipath or antenna arrays.",
  },
  {
    name: "terrain_clearance_m",
    supported: false,
    reason: "Terrain elevation profiles and Fresnel clearance are deferred beyond v0.1.",
  },
  {
    name: "coverage_probability",
    supported: false,
    reason: "Analytical baselines do not establish real-world coverage or reachability.",
  },
  {
    name: "hf_skywave_reachability",
    supported: false,
    reason: "Ionospheric HF skywave propagation is out of scope for terrestrial v0.1.",
  },
  {
    name: "empirical_confidence_interval_db",
    supported: false,
    reason: "No calibrated field observations exist in v0.1 to support empirical intervals.",
  },
];

export const DISCOVERY_FIXTURE: ModelDiscoveryResponse = {
  schema_version: "0.1",
  models: [
    {
      model_id: "fspl",
      version: "0.1.0",
      display_name: "Free-Space Path Loss (FSPL)",
      summary: "Analytical ITU-R P.525 free-space attenuation.",
      category: "analytical_physics",
      deterministic_default: true,
      supports_seeded_stochasticity: false,
      supports_terrain: false,
      supports_aoa: false,
      supports_hf_skywave: false,
      is_empirically_calibrated: false,
      parameters: [],
      applicability: {
        min_frequency_mhz: null,
        max_frequency_mhz: null,
        min_distance_m: null,
        max_distance_m: null,
        environments: ["free_space_ideal"],
        notes: ["Idealized far-field unobstructed lower-bound reference."],
      },
      assumptions: [
        "Unobstructed free-space far-field propagation between isotropic radiators.",
        "Exact SI speed-of-light formulation (ITU-R P.525): L = 20 log10(4*pi*d*f/c).",
      ],
      limitations: [
        "Does not model terrain elevation, Fresnel clearance, buildings, or foliage.",
        "Theoretical path loss does not establish real-world reachability or coverage.",
      ],
      unsupported_metrics: UNSUPPORTED_METRICS_FIXTURE,
    },
    {
      model_id: "log_distance",
      version: "0.1.0",
      display_name: "Log-Distance Path Loss",
      summary: "Configurable log-distance baseline with optional seeded shadowing.",
      category: "empirical_baseline",
      deterministic_default: true,
      supports_seeded_stochasticity: true,
      supports_terrain: false,
      supports_aoa: false,
      supports_hf_skywave: false,
      is_empirically_calibrated: false,
      parameters: [
        {
          name: "reference_distance_m",
          value_type: "float",
          unit: "m",
          required: true,
          default: null,
          description: "Reference distance d0 in meters.",
          constraints: "> 0",
        },
        {
          name: "reference_loss_db",
          value_type: "float",
          unit: "dB",
          required: true,
          default: null,
          description: "Explicit reference loss PL(d0) in dB.",
          constraints: "finite",
        },
        {
          name: "path_loss_exponent",
          value_type: "float",
          unit: "dimensionless",
          required: true,
          default: null,
          description: "Positive path-loss decay exponent n.",
          constraints: "> 0",
        },
        {
          name: "shadowing_std_db",
          value_type: "float",
          unit: "dB",
          required: false,
          default: 0,
          description: "Optional Gaussian shadowing std deviation.",
          constraints: ">= 0",
        },
        {
          name: "random_seed",
          value_type: "int",
          unit: null,
          required: false,
          default: null,
          description: "PRNG seed required when shadowing_std_db > 0.",
          constraints: "integer",
        },
      ],
      applicability: {
        min_frequency_mhz: null,
        max_frequency_mhz: null,
        min_distance_m: null,
        max_distance_m: null,
        environments: ["terrestrial_parameterized_baseline"],
        notes: ["Requires path distance_m >= reference_distance_m."],
      },
      assumptions: [
        "Parameterized log-distance decay: PL(d) = PL(d0) + 10n log10(d/d0) + X_sigma.",
        "Parameters are explicit user assumptions rather than fitted site values.",
      ],
      limitations: [
        "Valid only for distances greater than or equal to reference_distance_m.",
        "Does not claim empirical accuracy without calibrated site measurements.",
      ],
      unsupported_metrics: UNSUPPORTED_METRICS_FIXTURE,
    },
  ],
};

/**
 * Matches ANALYTICAL_FIXTURES.json ("vhf": 5 km, 146.52 MHz, 5 W, 0 gains/losses).
 */
export const FSPL_5KM_RESPONSE_FIXTURE: PredictionResponse = {
  schema_version: "0.1",
  provenance: "analytical_modeled",
  empirical_validation_status: "unvalidated_analytical_baseline",
  model: {
    model_id: "fspl",
    version: "0.1.0",
    display_name: "Free-Space Path Loss (FSPL)",
  },
  transmitter: {
    coordinates: { latitude: 36.1, longitude: -115.2 },
    power_dbm: 36.98970004336019,
    antenna_gain_dbi: 0,
  },
  receiver: {
    coordinates: { latitude: 36.145, longitude: -115.2 },
    antenna_gain_dbi: 0,
  },
  frequency_mhz: 146.52,
  frequency_hz: 146_520_000,
  distance_km: 5.0,
  distance_m: 5_000.0,
  path_loss_db: 89.74512151,
  received_power_dbm: -52.75542147,
  link_budget: {
    tx_power_dbm: 36.98970004336019,
    tx_antenna_gain_dbi: 0,
    rx_antenna_gain_dbi: 0,
    path_loss_db: 89.74512151,
    additional_losses_db: 0,
    received_power_dbm: -52.75542147,
  },
  parameters_used: {},
  units: {
    coordinates: "WGS84 decimal degrees",
    distance_m: "m",
    distance_km: "km",
    frequency_hz: "Hz",
    frequency_mhz: "MHz",
    tx_power_dbm: "dBm",
    antenna_gain_dbi: "dBi",
    additional_losses_db: "dB",
    path_loss_db: "dB",
    received_power_dbm: "dBm",
  },
  assumptions: [
    "Unobstructed free-space far-field propagation between isotropic radiators.",
    "Exact SI speed-of-light formulation (ITU-R P.525): L = 20 log10(4*pi*d*f/c).",
  ],
  warnings: [],
  unsupported_metrics: UNSUPPORTED_METRICS_FIXTURE,
};

/**
 * Matches ANALYTICAL_FIXTURES.json ("log-distance": 1 km, d0=100 m, L0=55.77 dB, n=3, 5 W).
 */
export const LOG_DISTANCE_RESPONSE_FIXTURE: PredictionResponse = {
  ...FSPL_5KM_RESPONSE_FIXTURE,
  model: {
    model_id: "log_distance",
    version: "0.1.0",
    display_name: "Log-Distance Path Loss",
  },
  distance_km: 1.0,
  distance_m: 1_000.0,
  path_loss_db: 85.77,
  received_power_dbm: -48.78029996,
  link_budget: {
    tx_power_dbm: 36.98970004336019,
    tx_antenna_gain_dbi: 0,
    rx_antenna_gain_dbi: 0,
    path_loss_db: 85.77,
    additional_losses_db: 0,
    received_power_dbm: -48.78029996,
  },
  parameters_used: {
    reference_distance_m: 100,
    reference_loss_db: 55.77,
    path_loss_exponent: 3,
    shadowing_std_db: 0,
    shadowing_sample_db: 0,
  },
  assumptions: [
    "Parameterized log-distance decay: PL(d) = PL(d0) + 10n log10(d/d0) + X_sigma.",
  ],
  warnings: ["Output uses caller-supplied parameters; not empirically calibrated."],
};
