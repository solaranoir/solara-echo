/**
 * Bundled editable demonstration scenarios from Design Freeze (DF-014, DF-040).
 */

import type { ScenarioFormState } from "./types";

export interface DemonstrationScenario {
  id: string;
  title: string;
  suggestedChange: string;
  expected: string;
  limitations: string;
  state: ScenarioFormState;
}

const BASE_DEMO_STATE: ScenarioFormState = {
  frequencyMhz: "146.52",
  tuningStepMhz: 0.025,
  txPowerWatts: "5",
  txLatitude: "36.1000",
  txLongitude: "-115.2000",
  txGainDbi: "0",
  txFeedlineLossDb: "0",
  rxLatitude: "36.1450",
  rxLongitude: "-115.2000",
  rxGainDbi: "0",
  rxFeedlineLossDb: "0",
  modelId: "fspl",
  referenceDistanceM: "100",
  referenceLossDb: "55.77",
  pathLossExponent: "3",
  shadowingStdDb: "0",
  randomSeed: "",
};

export const DEFAULT_SCENARIO: ScenarioFormState = { ...BASE_DEMO_STATE };

export const BAND_PRESETS: readonly { label: string; frequencyMhz: string }[] = [
  { label: "6m", frequencyMhz: "52.525" },
  { label: "2m", frequencyMhz: "146.52" },
  { label: "70cm", frequencyMhz: "446" },
  { label: "23cm", frequencyMhz: "1294.5" },
];

export const TUNING_STEPS: readonly { label: string; stepMhz: number }[] = [
  { label: "5 kHz", stepMhz: 0.005 },
  { label: "25 kHz", stepMhz: 0.025 },
  { label: "1 MHz", stepMhz: 1 },
  { label: "10 MHz", stepMhz: 10 },
];

export const DEMONSTRATION_SCENARIOS: readonly DemonstrationScenario[] = [
  {
    id: "EXP-001",
    title: "The space between stations",
    suggestedChange: "Move RX farther away",
    expected: "Path loss increases with separation distance",
    limitations: "Synthetic ~5 km coordinates; no terrain or reliability prediction.",
    state: { ...BASE_DEMO_STATE },
  },
  {
    id: "EXP-002",
    title: "Frequency frontier",
    suggestedChange: "Switch from 2m (146.52 MHz) to 70cm (446 MHz)",
    expected: "FSPL increases by ~9.67 dB at the same distance",
    limitations: "Synthetic ~5 km coordinates; free-space aperture effect only.",
    state: { ...BASE_DEMO_STATE, frequencyMhz: "446" },
  },
  {
    id: "EXP-003",
    title: "The power paradox",
    suggestedChange: "Increase TX power from 5 W to 50 W (+10 dB)",
    expected: "Received power rises 10 dB while path loss stays unchanged",
    limitations: "Synthetic ~5 km coordinates; does not establish real-world reachability.",
    state: { ...BASE_DEMO_STATE, txPowerWatts: "50" },
  },
  {
    id: "EXP-004",
    title: "Gain without watts",
    suggestedChange: "Add 3 dBi TX antenna gain at 5 W",
    expected: "Received power increases 3 dB without raising transmitter watts",
    limitations: "Idealized scalar gain; directional patterns are not modeled in v0.1.",
    state: { ...BASE_DEMO_STATE, txGainDbi: "3" },
  },
  {
    id: "EXP-005",
    title: "Beyond free space",
    suggestedChange: "Switch to log-distance (d0 = 100 m, L0 = 55.77 dB, n = 3)",
    expected: "Attenuation grows faster than free space (30 dB/decade vs 20 dB/decade)",
    limitations: "Parameters are explicit assumptions, not empirically fitted site values.",
    state: {
      ...BASE_DEMO_STATE,
      modelId: "log_distance",
      referenceDistanceM: "100",
      referenceLossDb: "55.77",
      pathLossExponent: "3",
      shadowingStdDb: "0",
      randomSeed: "",
    },
  },
];
