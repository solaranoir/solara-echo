/**
 * Client-side scenario validation and lossless adapter to PredictionRequestPayload.
 *
 * Ensures invalid inputs are caught before sending and never presented as valid
 * predictions (SE-MVP-S14, DF-044, DF-046).
 */

import type {
  ModelParameterValue,
  PredictionRequestPayload,
  ScenarioFormState,
} from "./types";
import { coordinatesAreCoincident, wattsToDbm } from "./units";

export interface ScenarioValidationResult {
  ok: boolean;
  fieldErrors: Record<string, string>;
  summaryError: string | null;
  payload: PredictionRequestPayload | null;
  txFeedlineLossDb: number;
  rxFeedlineLossDb: number;
}

function parseFiniteNumber(raw: string): number | null {
  const trimmed = raw.trim();
  if (!trimmed) {
    return null;
  }
  const parsed = Number(trimmed);
  return Number.isFinite(parsed) ? parsed : null;
}

export function validateScenario(state: ScenarioFormState): ScenarioValidationResult {
  const fieldErrors: Record<string, string> = {};

  const frequencyMhz = parseFiniteNumber(state.frequencyMhz);
  if (frequencyMhz === null || frequencyMhz <= 0) {
    fieldErrors.frequencyMhz = "Frequency must be a finite number greater than 0 MHz.";
  }

  const txPowerWatts = parseFiniteNumber(state.txPowerWatts);
  if (txPowerWatts === null || txPowerWatts <= 0) {
    fieldErrors.txPowerWatts = "Transmit power must be a finite number greater than 0 W.";
  }

  const txLat = parseFiniteNumber(state.txLatitude);
  if (txLat === null || txLat < -90 || txLat > 90) {
    fieldErrors.txLatitude = "TX latitude must be between -90 and 90 degrees.";
  }

  const txLon = parseFiniteNumber(state.txLongitude);
  if (txLon === null || txLon < -180 || txLon > 180) {
    fieldErrors.txLongitude = "TX longitude must be between -180 and 180 degrees.";
  }

  const rxLat = parseFiniteNumber(state.rxLatitude);
  if (rxLat === null || rxLat < -90 || rxLat > 90) {
    fieldErrors.rxLatitude = "RX latitude must be between -90 and 90 degrees.";
  }

  const rxLon = parseFiniteNumber(state.rxLongitude);
  if (rxLon === null || rxLon < -180 || rxLon > 180) {
    fieldErrors.rxLongitude = "RX longitude must be between -180 and 180 degrees.";
  }

  const txGainDbi = parseFiniteNumber(state.txGainDbi);
  if (txGainDbi === null) {
    fieldErrors.txGainDbi = "TX antenna gain must be a finite number (dBi).";
  }

  const rxGainDbi = parseFiniteNumber(state.rxGainDbi);
  if (rxGainDbi === null) {
    fieldErrors.rxGainDbi = "RX antenna gain must be a finite number (dBi).";
  }

  const txLossDb = parseFiniteNumber(state.txFeedlineLossDb);
  if (txLossDb === null || txLossDb < 0) {
    fieldErrors.txFeedlineLossDb = "TX feedline loss must be 0 dB or greater.";
  }

  const rxLossDb = parseFiniteNumber(state.rxFeedlineLossDb);
  if (rxLossDb === null || rxLossDb < 0) {
    fieldErrors.rxFeedlineLossDb = "RX feedline loss must be 0 dB or greater.";
  }

  if (
    txLat !== null &&
    txLon !== null &&
    rxLat !== null &&
    rxLon !== null &&
    !fieldErrors.txLatitude &&
    !fieldErrors.txLongitude &&
    !fieldErrors.rxLatitude &&
    !fieldErrors.rxLongitude
  ) {
    if (
      coordinatesAreCoincident(
        { latitude: txLat, longitude: txLon },
        { latitude: rxLat, longitude: rxLon },
      )
    ) {
      fieldErrors.coordinates =
        "Transmitter and receiver coordinates must not be coincident; a positive distance is required.";
    }
  }

  const modelParameters: Record<string, ModelParameterValue> = {};
  if (!state.modelId.trim()) {
    fieldErrors.modelId = "Select a propagation model.";
  } else if (state.modelId === "log_distance") {
    const d0 = parseFiniteNumber(state.referenceDistanceM);
    if (d0 === null || d0 <= 0) {
      fieldErrors.referenceDistanceM = "Reference distance must be greater than 0 m.";
    }
    const l0 = parseFiniteNumber(state.referenceLossDb);
    if (l0 === null) {
      fieldErrors.referenceLossDb = "Reference loss must be a finite value in dB.";
    }
    const exponent = parseFiniteNumber(state.pathLossExponent);
    if (exponent === null || exponent <= 0) {
      fieldErrors.pathLossExponent = "Path-loss exponent must be greater than 0.";
    }
    const sigma = parseFiniteNumber(state.shadowingStdDb);
    if (sigma === null || sigma < 0) {
      fieldErrors.shadowingStdDb = "Shadowing standard deviation must be 0 dB or greater.";
    }

    const trimmedSeed = state.randomSeed.trim();
    let parsedSeed: number | null = null;
    if (trimmedSeed !== "") {
      const candidate = Number(trimmedSeed);
      if (!Number.isInteger(candidate)) {
        fieldErrors.randomSeed = "Random seed must be a whole integer.";
      } else {
        parsedSeed = candidate;
      }
    }
    if (sigma !== null && sigma > 0 && parsedSeed === null && !fieldErrors.randomSeed) {
      fieldErrors.randomSeed =
        "Random seed is required when shadowing standard deviation is greater than 0 dB.";
    }

    if (d0 !== null && l0 !== null && exponent !== null && sigma !== null) {
      modelParameters.reference_distance_m = d0;
      modelParameters.reference_loss_db = l0;
      modelParameters.path_loss_exponent = exponent;
      modelParameters.shadowing_std_db = sigma;
      if (parsedSeed !== null) {
        modelParameters.random_seed = parsedSeed;
      }
    }
  }

  const firstError = Object.values(fieldErrors)[0] ?? null;
  if (
    firstError !== null ||
    frequencyMhz === null ||
    txPowerWatts === null ||
    txLat === null ||
    txLon === null ||
    rxLat === null ||
    rxLon === null ||
    txGainDbi === null ||
    rxGainDbi === null ||
    txLossDb === null ||
    rxLossDb === null
  ) {
    return {
      ok: false,
      fieldErrors,
      summaryError: firstError,
      payload: null,
      txFeedlineLossDb: txLossDb ?? 0,
      rxFeedlineLossDb: rxLossDb ?? 0,
    };
  }

  const payload: PredictionRequestPayload = {
    schema_version: "0.1",
    model_id: state.modelId.trim(),
    transmitter: {
      coordinates: { latitude: txLat, longitude: txLon },
      power_dbm: wattsToDbm(txPowerWatts),
      antenna_gain_dbi: txGainDbi,
    },
    receiver: {
      coordinates: { latitude: rxLat, longitude: rxLon },
      antenna_gain_dbi: rxGainDbi,
    },
    frequency_mhz: frequencyMhz,
    additional_losses_db: txLossDb + rxLossDb,
    model_parameters: modelParameters,
  };

  return {
    ok: true,
    fieldErrors: {},
    summaryError: null,
    payload,
    txFeedlineLossDb: txLossDb,
    rxFeedlineLossDb: rxLossDb,
  };
}
