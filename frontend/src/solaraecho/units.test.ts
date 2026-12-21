import { describe, expect, it } from "vitest";

import { DEFAULT_SCENARIO } from "./scenarios";
import {
  coordinatesAreCoincident,
  dbmToWatts,
  formatFixed,
  previewFsplDb,
  previewGreatCircleMeters,
  previewLogDistanceMeanDb,
  wattsToDbm,
  wrapLongitude,
} from "./units";
import { validateScenario } from "./validation";

describe("Scientific unit helpers", () => {
  it("converts watts to dBm and back accurately", () => {
    expect(wattsToDbm(5)).toBeCloseTo(36.98970004, 6);
    expect(wattsToDbm(1)).toBeCloseTo(30.0, 9);
    expect(dbmToWatts(30)).toBeCloseTo(1.0, 9);
    expect(() => wattsToDbm(0)).toThrow(RangeError);
    expect(() => wattsToDbm(-5)).toThrow(RangeError);
    expect(() => dbmToWatts(Number.NaN)).toThrow(RangeError);
  });

  it("wraps antimeridian longitudes and detects coincident coordinates including poles", () => {
    expect(wrapLongitude(181)).toBeCloseTo(-179, 9);
    expect(wrapLongitude(-181)).toBeCloseTo(179, 9);
    expect(
      coordinatesAreCoincident(
        { latitude: 36.1, longitude: -115.2 },
        { latitude: 36.1, longitude: -115.2 },
      ),
    ).toBe(true);
    expect(
      coordinatesAreCoincident(
        { latitude: 90, longitude: 0 },
        { latitude: 90, longitude: 120 },
      ),
    ).toBe(true);
    expect(
      coordinatesAreCoincident(
        { latitude: 12, longitude: -180 },
        { latitude: 12, longitude: 180 },
      ),
    ).toBe(true);
    expect(
      previewGreatCircleMeters(
        { latitude: 0, longitude: 179.5 },
        { latitude: 0, longitude: -179.5 },
      ),
    ).toBeCloseTo(111_195, -2);
  });

  it("matches ANALYTICAL_FIXTURES.json for FSPL and log-distance preview curves", () => {
    expect(previewFsplDb(146.52, 5000)).toBeCloseTo(89.74512151, 5);
    expect(previewFsplDb(446, 5000)).toBeCloseTo(99.41388048, 5);
    expect(previewLogDistanceMeanDb(1000, 100, 55.77, 3)).toBeCloseTo(85.77, 6);
    expect(formatFixed(Number.NaN)).toBe("—");
  });
});

describe("Scenario validation and API payload adapter", () => {
  it("converts valid default FSPL scenario into PredictionRequestPayload", () => {
    const result = validateScenario(DEFAULT_SCENARIO);
    expect(result.ok).toBe(true);
    expect(result.payload).not.toBeNull();
    expect(result.payload?.schema_version).toBe("0.1");
    expect(result.payload?.model_id).toBe("fspl");
    expect(result.payload?.frequency_mhz).toBe(146.52);
    expect(result.payload?.transmitter.power_dbm).toBeCloseTo(36.98970004, 5);
    expect(result.payload?.additional_losses_db).toBe(0);
  });

  it("sums TX and RX feedline losses and builds log_distance model parameters", () => {
    const result = validateScenario({
      ...DEFAULT_SCENARIO,
      txFeedlineLossDb: "1.25",
      rxFeedlineLossDb: "0.75",
      modelId: "log_distance",
      referenceDistanceM: "100",
      referenceLossDb: "55.77",
      pathLossExponent: "3",
      shadowingStdDb: "2.5",
      randomSeed: "42",
    });

    expect(result.ok).toBe(true);
    expect(result.payload?.additional_losses_db).toBeCloseTo(2.0, 9);
    expect(result.payload?.model_parameters).toEqual({
      reference_distance_m: 100,
      reference_loss_db: 55.77,
      path_loss_exponent: 3,
      shadowing_std_db: 2.5,
      random_seed: 42,
    });
  });

  it("rejects invalid frequency, power, coordinates, coincident stations, and missing seed", () => {
    expect(validateScenario({ ...DEFAULT_SCENARIO, frequencyMhz: "0" }).ok).toBe(false);
    expect(validateScenario({ ...DEFAULT_SCENARIO, txPowerWatts: "-1" }).ok).toBe(false);
    expect(validateScenario({ ...DEFAULT_SCENARIO, txLatitude: "95" }).ok).toBe(false);
    expect(validateScenario({ ...DEFAULT_SCENARIO, rxLongitude: "-185" }).ok).toBe(false);
    expect(validateScenario({ ...DEFAULT_SCENARIO, txFeedlineLossDb: "-0.5" }).ok).toBe(false);

    const coincident = validateScenario({
      ...DEFAULT_SCENARIO,
      rxLatitude: DEFAULT_SCENARIO.txLatitude,
      rxLongitude: DEFAULT_SCENARIO.txLongitude,
    });
    expect(coincident.ok).toBe(false);
    expect(coincident.fieldErrors.coordinates).toContain("coincident");

    const missingSeed = validateScenario({
      ...DEFAULT_SCENARIO,
      modelId: "log_distance",
      shadowingStdDb: "3",
      randomSeed: "",
    });
    expect(missingSeed.ok).toBe(false);
    expect(missingSeed.fieldErrors.randomSeed).toContain("Random seed is required");
  });
});
