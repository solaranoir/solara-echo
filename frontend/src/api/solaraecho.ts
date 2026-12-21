/**
 * Typed SolaraEcho API client matching Radio Atlas's frontend/src/api/* conventions
 * (ADR-001, SE-MVP-E03, SE-MVP-S14).
 *
 * Endpoints:
 * - GET  /api/v1/solaraecho/models
 * - POST /api/v1/solaraecho/predict
 */

import type {
  ModelDiscoveryResponse,
  PredictionRequestPayload,
  PredictionResponse,
} from "../solaraecho/types";

const DEFAULT_API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export class SolaraEchoApiError extends Error {
  readonly status: number;
  readonly code: string | null;
  readonly details: unknown[] | null;

  constructor(
    message: string,
    status: number,
    code: string | null = null,
    details: unknown[] | null = null,
  ) {
    super(message);
    this.name = "SolaraEchoApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

interface RawErrorBody {
  error?: {
    code?: unknown;
    message?: unknown;
    details?: unknown;
  };
}

async function parseErrorResponse(response: Response): Promise<SolaraEchoApiError> {
  try {
    const body = (await response.json()) as RawErrorBody;
    const code = typeof body?.error?.code === "string" ? body.error.code : null;
    const message =
      typeof body?.error?.message === "string" && body.error.message.trim().length > 0
        ? body.error.message
        : `SolaraEcho API request failed with HTTP ${response.status}.`;
    const details = Array.isArray(body?.error?.details) ? body.error.details : null;
    return new SolaraEchoApiError(message, response.status, code, details);
  } catch {
    return new SolaraEchoApiError(
      `SolaraEcho API request failed with HTTP ${response.status}.`,
      response.status,
    );
  }
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function assertDiscoveryContract(data: unknown): ModelDiscoveryResponse {
  if (
    !isObject(data) ||
    data.schema_version !== "0.1" ||
    !Array.isArray(data.models)
  ) {
    throw new SolaraEchoApiError(
      "Unexpected model discovery response contract from SolaraEcho API.",
      502,
      "invalid_discovery_response",
    );
  }
  return data as unknown as ModelDiscoveryResponse;
}

function assertPredictionContract(data: unknown): PredictionResponse {
  if (
    !isObject(data) ||
    data.schema_version !== "0.1" ||
    !isObject(data.model) ||
    typeof data.path_loss_db !== "number" ||
    !Number.isFinite(data.path_loss_db) ||
    typeof data.received_power_dbm !== "number" ||
    !Number.isFinite(data.received_power_dbm) ||
    typeof data.distance_m !== "number" ||
    !Number.isFinite(data.distance_m) ||
    !Array.isArray(data.assumptions) ||
    !Array.isArray(data.unsupported_metrics)
  ) {
    throw new SolaraEchoApiError(
      "Unexpected prediction response contract from SolaraEcho API.",
      502,
      "invalid_prediction_response",
    );
  }
  return data as unknown as PredictionResponse;
}

export interface SolaraEchoApiOptions {
  baseUrl?: string;
  signal?: AbortSignal;
  fetchImpl?: typeof fetch;
}

export async function fetchSolaraEchoModels(
  options: SolaraEchoApiOptions & { defaultOnly?: boolean } = {},
): Promise<ModelDiscoveryResponse> {
  const baseUrl = options.baseUrl ?? DEFAULT_API_BASE_URL;
  const fetchFn = options.fetchImpl ?? fetch;
  const url = new URL("/api/v1/solaraecho/models", baseUrl);
  if (options.defaultOnly) {
    url.searchParams.set("default_only", "true");
  }

  const response = await fetchFn(url.toString(), {
    method: "GET",
    headers: { Accept: "application/json" },
    signal: options.signal,
  });

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  const body: unknown = await response.json();
  return assertDiscoveryContract(body);
}

export async function runSolaraEchoPrediction(
  payload: PredictionRequestPayload,
  options: SolaraEchoApiOptions = {},
): Promise<PredictionResponse> {
  const baseUrl = options.baseUrl ?? DEFAULT_API_BASE_URL;
  const fetchFn = options.fetchImpl ?? fetch;
  const url = new URL("/api/v1/solaraecho/predict", baseUrl);

  const response = await fetchFn(url.toString(), {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
    signal: options.signal,
  });

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  const body: unknown = await response.json();
  return assertPredictionContract(body);
}
