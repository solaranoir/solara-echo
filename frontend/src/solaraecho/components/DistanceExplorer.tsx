import { useState } from "react";

import type { PredictionResponse } from "../types";
import { formatFixed, previewFsplDb, previewLogDistanceMeanDb } from "../units";

export interface DistanceExplorerProps {
  prediction: PredictionResponse;
}

/**
 * Interactive hypothetical distance explorer (DF-025, DF-032, Prototype v4).
 *
 * Explicitly labeled as an analytical preview curve that does not move stations
 * or alter the authoritative backend prediction.
 */
export function DistanceExplorer({ prediction }: DistanceExplorerProps) {
  const isLogDistance = prediction.model.model_id === "log_distance";
  const d0 =
    isLogDistance && typeof prediction.parameters_used.reference_distance_m === "number"
      ? prediction.parameters_used.reference_distance_m
      : Math.max(1, prediction.distance_m / 20);
  const l0 =
    isLogDistance && typeof prediction.parameters_used.reference_loss_db === "number"
      ? prediction.parameters_used.reference_loss_db
      : 0;
  const exponent =
    isLogDistance && typeof prediction.parameters_used.path_loss_exponent === "number"
      ? prediction.parameters_used.path_loss_exponent
      : 2;

  const minM = isLogDistance ? d0 : Math.max(1, prediction.distance_m / 20);
  const maxM = Math.max(minM * 1.1, prediction.distance_m * 2);

  const [probeDistanceM, setProbeDistanceM] = useState<number>(prediction.distance_m);
  const clampedProbeM = Math.min(maxM, Math.max(minM, probeDistanceM));

  const curveLossAt = (distanceM: number): number =>
    isLogDistance
      ? previewLogDistanceMeanDb(distanceM, d0, l0, exponent)
      : previewFsplDb(prediction.frequency_mhz, distanceM);

  const samplePoints = Array.from({ length: 81 }, (_, index) => {
    const d = minM + ((maxM - minM) * index) / 80;
    return [d, curveLossAt(d)] as const;
  });

  const loLoss = samplePoints[0]?.[1] ?? 0;
  const hiLoss = samplePoints[samplePoints.length - 1]?.[1] ?? loLoss + 1;
  const lossSpan = Math.max(hiLoss - loLoss, 1e-6);

  const xFor = (d: number) => 50 + ((d - minM) / Math.max(maxM - minM, 1e-6)) * 520;
  const yFor = (loss: number) => 180 - ((loss - loLoss) / lossSpan) * 145;

  const probeLoss = curveLossAt(clampedProbeM);
  const probeRxDbm = prediction.received_power_dbm + prediction.path_loss_db - probeLoss;

  return (
    <div>
      <svg
        viewBox="0 0 600 220"
        width="100%"
        role="img"
        aria-label="Illustrative analytical path loss versus distance curve"
      >
        <path d="M50 20V180H570" stroke="#a4b8c5" fill="none" />
        <polyline
          points={samplePoints.map(([d, loss]) => `${xFor(d)},${yFor(loss)}`).join(" ")}
          stroke="#53c9b5"
          strokeWidth="3"
          fill="none"
        />
        <circle
          cx={xFor(prediction.distance_m)}
          cy={yFor(prediction.path_loss_db)}
          r="5"
          fill="#d9ad65"
        />
        <circle
          cx={xFor(clampedProbeM)}
          cy={yFor(probeLoss)}
          r="7"
          fill="none"
          stroke="#e8eff1"
          strokeWidth="2"
        />
        <g fill="#a4b8c5" fontSize="11">
          <text x="5" y="35">
            {formatFixed(hiLoss)}
          </text>
          <text x="5" y="180">
            {formatFixed(loLoss)}
          </text>
          <text x="50" y="200">
            {formatFixed(minM / 1000)} km
          </text>
          <text x="505" y="200">
            {formatFixed(maxM / 1000)} km
          </text>
          <text x="50" y="14">
            Path loss (dB)
          </text>
        </g>
      </svg>

      <div className="se-explorer">
        <div className="se-toolbar">
          <div>
            <strong>Distance explorer</strong>
            <br />
            <small className="se-muted">
              Hypothetical analytical curve · preview only, does not move stations
            </small>
          </div>
          <button type="button" onClick={() => setProbeDistanceM(prediction.distance_m)}>
            Actual path
          </button>
        </div>
        <input
          aria-label="Hypothetical distance slider (meters)"
          type="range"
          min={minM}
          max={maxM}
          step="any"
          value={clampedProbeM}
          onChange={(event) => setProbeDistanceM(Number(event.target.value))}
        />
        <div className="se-scale" aria-hidden="true">
          <span>{formatFixed(minM / 1000)} km</span>
          <span>{formatFixed(maxM / 1000)} km</span>
        </div>
        <p style={{ margin: "8px 0 0", fontFamily: "var(--echo-font-mono)" }}>
          <strong>{formatFixed(clampedProbeM / 1000)} km</strong> · {formatFixed(probeLoss)} dB
          path loss · {formatFixed(probeRxDbm)} dBm theoretical received power
        </p>
      </div>
    </div>
  );
}
