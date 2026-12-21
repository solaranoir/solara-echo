import { describe, expect, it, vi } from "vitest";

import {
  fetchSolaraEchoModels,
  runSolaraEchoPrediction,
  SolaraEchoApiError,
} from "./solaraecho";
import {
  DISCOVERY_FIXTURE,
  FSPL_5KM_RESPONSE_FIXTURE,
} from "../solaraecho/testFixtures";
import type { PredictionRequestPayload } from "../solaraecho/types";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const SAMPLE_PAYLOAD: PredictionRequestPayload = {
  schema_version: "0.1",
  model_id: "fspl",
  transmitter: {
    coordinates: { latitude: 36.1, longitude: -115.2 },
    power_dbm: 36.9897,
    antenna_gain_dbi: 0,
  },
  receiver: {
    coordinates: { latitude: 36.145, longitude: -115.2 },
    antenna_gain_dbi: 0,
  },
  frequency_mhz: 146.52,
  additional_losses_db: 0,
  model_parameters: {},
};

describe("SolaraEcho API client", () => {
  it("fetches model discovery response and supports default_only query", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(jsonResponse(DISCOVERY_FIXTURE));
    const result = await fetchSolaraEchoModels({
      baseUrl: "http://api.local",
      defaultOnly: true,
      fetchImpl: fetchMock,
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "http://api.local/api/v1/solaraecho/models?default_only=true",
      expect.objectContaining({ method: "GET" }),
    );
    expect(result.models).toHaveLength(2);
    expect(result.models[0]?.model_id).toBe("fspl");
  });

  it("rejects malformed discovery payloads", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      jsonResponse({ schema_version: "9.9", models: "bad" }),
    );
    await expect(
      fetchSolaraEchoModels({ baseUrl: "http://api.local", fetchImpl: fetchMock }),
    ).rejects.toMatchObject({
      code: "invalid_discovery_response",
      status: 502,
    });
  });

  it("posts prediction request and returns validated response", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse(FSPL_5KM_RESPONSE_FIXTURE));
    const result = await runSolaraEchoPrediction(SAMPLE_PAYLOAD, {
      baseUrl: "http://api.local",
      fetchImpl: fetchMock,
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "http://api.local/api/v1/solaraecho/predict",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify(SAMPLE_PAYLOAD),
      }),
    );
    expect(result.path_loss_db).toBeCloseTo(89.74512151, 6);
    expect(result.received_power_dbm).toBeCloseTo(-52.75542147, 6);
  });

  it("parses Radio Atlas structured 422 API errors with code and details", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      jsonResponse(
        {
          error: {
            code: "model_not_applicable",
            message: "distance 50 m is below reference_distance_m (100 m)",
            details: [{ loc: ["body", "model_parameters"] }],
          },
        },
        422,
      ),
    );

    await expect(
      runSolaraEchoPrediction(SAMPLE_PAYLOAD, {
        baseUrl: "http://api.local",
        fetchImpl: fetchMock,
      }),
    ).rejects.toSatisfy((error: unknown) => {
      return (
        error instanceof SolaraEchoApiError &&
        error.status === 422 &&
        error.code === "model_not_applicable" &&
        error.message.includes("reference_distance_m") &&
        Array.isArray(error.details)
      );
    });
  });

  it("falls back cleanly when error body is not JSON and rejects malformed predictions", async () => {
    const nonJsonFetch = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(new Response("Bad Gateway", { status: 502 }));
    await expect(
      runSolaraEchoPrediction(SAMPLE_PAYLOAD, {
        baseUrl: "http://api.local",
        fetchImpl: nonJsonFetch,
      }),
    ).rejects.toMatchObject({ status: 502, code: null });

    const malformedFetch = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({ schema_version: "0.1", path_loss_db: "bad" }));
    await expect(
      runSolaraEchoPrediction(SAMPLE_PAYLOAD, {
        baseUrl: "http://api.local",
        fetchImpl: malformedFetch,
      }),
    ).rejects.toMatchObject({ code: "invalid_prediction_response" });
  });
});
