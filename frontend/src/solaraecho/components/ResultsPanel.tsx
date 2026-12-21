import { useState } from "react";

import type {
  ExperimentSnapshot,
  ModelCapabilities,
  PredictionFreshness,
  PredictionResponse,
  ResultTab,
} from "../types";
import { formatFixed } from "../units";
import { DistanceExplorer } from "./DistanceExplorer";
import { SignalJourney } from "./SignalJourney";

export interface ResultsPanelProps {
  prediction: PredictionResponse | null;
  modelCapabilities: ModelCapabilities | null;
  freshness: PredictionFreshness;
  txFeedlineLossDb: number;
  rxFeedlineLossDb: number;
  baselineSnapshot: ExperimentSnapshot | null;
  trialSnapshot: ExperimentSnapshot | null;
  onCaptureBaseline: () => void;
  onCaptureTrial: () => void;
  onClearComparison: () => void;
}

const FRESHNESS_LABELS: Record<PredictionFreshness, { text: string; className: string }> = {
  idle: { text: "Ready", className: "se-badge" },
  loading: { text: "Calculating…", className: "se-badge se-badge--loading" },
  fresh: { text: "Calculated · Backend API", className: "se-badge se-badge--fresh" },
  stale: { text: "Inputs changed · recalculate", className: "se-badge se-badge--stale" },
  error: { text: "Prediction failed", className: "se-badge se-badge--error" },
};

function downloadJson(filename: string, data: unknown): void {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

/**
 * Prediction results, link budget, model transparency, and scenario comparison
 * panel (SE-MVP-S15, DF-030..DF-035, DF-039).
 */
export function ResultsPanel({
  prediction,
  modelCapabilities,
  freshness,
  txFeedlineLossDb,
  rxFeedlineLossDb,
  baselineSnapshot,
  trialSnapshot,
  onCaptureBaseline,
  onCaptureTrial,
  onClearComparison,
}: ResultsPanelProps) {
  const [activeTab, setActiveTab] = useState<ResultTab>("overview");

  const hasValidResult = freshness === "fresh" && prediction !== null;
  const statusInfo = FRESHNESS_LABELS[freshness];

  return (
    <>
      <section className="se-panel" aria-label="Prediction results">
        <div className="se-toolbar">
          <h2 style={{ margin: 0 }}>Prediction results</h2>
          <span className={statusInfo.className} role="status">
            {statusInfo.text}
          </span>
        </div>

        <div className="se-metrics" aria-label="Primary scientific readouts">
          <div className="se-metric">
            <small>PATH LOSS</small>
            <strong data-testid="readout-path-loss">
              {hasValidResult ? formatFixed(prediction.path_loss_db) : "—"}
            </strong>
            <small>{prediction?.units.path_loss_db ?? "dB"}</small>
          </div>

          <div className="se-metric se-metric--rx">
            <small>RECEIVED POWER</small>
            <strong data-testid="readout-received-power">
              {hasValidResult ? formatFixed(prediction.received_power_dbm) : "—"}
            </strong>
            <small>{prediction?.units.received_power_dbm ?? "dBm"}</small>
          </div>

          <div className="se-metric">
            <small>SURFACE DISTANCE</small>
            <strong data-testid="readout-distance-km">
              {hasValidResult ? formatFixed(prediction.distance_km) : "—"}
            </strong>
            <small>
              {hasValidResult
                ? `${prediction.units.distance_km} (${formatFixed(prediction.distance_m, 1)} ${prediction.units.distance_m})`
                : "km"}
            </small>
          </div>

          <div className="se-metric">
            <small>MODEL &amp; VERSION</small>
            <strong data-testid="readout-model" style={{ fontSize: "16px" }}>
              {hasValidResult ? prediction.model.display_name : "—"}
            </strong>
            <small>
              {hasValidResult
                ? `${prediction.model.model_id} v${prediction.model.version} · schema v${prediction.schema_version}`
                : "v0.1"}
            </small>
          </div>
        </div>

        <SignalJourney
          prediction={prediction}
          txFeedlineLossDb={txFeedlineLossDb}
          rxFeedlineLossDb={rxFeedlineLossDb}
          isStale={!hasValidResult}
        />

        <p className="se-notice">
          Analytical estimate only (not empirically validated). Terrain, obstructions, Fresnel
          clearance, directional antenna patterns, interference, and ionospheric HF skywave
          propagation are not modeled in v0.1. The geometric connecting line does not establish
          line of sight or real-world coverage.
        </p>

        {hasValidResult && prediction.warnings.length > 0 && (
          <div className="se-notice" role="status" aria-label="Applicability warnings">
            <strong>Applicability advisories:</strong>
            <ul className="se-list">
              {prediction.warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          </div>
        )}

        <div className="se-tabs" role="tablist" aria-label="Result analysis views">
          {(
            [
              ["overview", "Overview"],
              ["budget", "Link budget"],
              ["analysis", "Analysis"],
              ["details", "Model details"],
            ] as const
          ).map(([tabId, label]) => (
            <button
              key={tabId}
              type="button"
              role="tab"
              aria-selected={activeTab === tabId}
              onClick={() => setActiveTab(tabId)}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="se-tab-panel" role="tabpanel">
          {!hasValidResult ? (
            <p className="se-muted">
              {freshness === "stale"
                ? "Previous results are hidden because inputs changed. Run prediction to calculate."
                : freshness === "error"
                  ? "No valid prediction available while errors are present."
                  : "Configure stations and run prediction to inspect analytical results."}
            </p>
          ) : activeTab === "overview" ? (
            <table className="se-table">
              <tbody>
                <tr>
                  <td>WGS84 surface distance</td>
                  <td>
                    {formatFixed(prediction.distance_km)} {prediction.units.distance_km} (
                    {formatFixed(prediction.distance_m, 1)} {prediction.units.distance_m})
                  </td>
                </tr>
                <tr>
                  <td>Carrier frequency</td>
                  <td>
                    {prediction.frequency_mhz} {prediction.units.frequency_mhz} (
                    {prediction.frequency_hz.toLocaleString("en-US")}{" "}
                    {prediction.units.frequency_hz})
                  </td>
                </tr>
                <tr>
                  <td>Model</td>
                  <td>
                    {prediction.model.display_name} ({prediction.model.model_id} v
                    {prediction.model.version})
                  </td>
                </tr>
                <tr>
                  <td>Provenance &amp; validation</td>
                  <td>
                    {prediction.provenance} · {prediction.empirical_validation_status}
                  </td>
                </tr>
              </tbody>
            </table>
          ) : activeTab === "budget" ? (
            <table className="se-table">
              <tbody>
                <tr>
                  <td>Transmit power</td>
                  <td>
                    {formatFixed(prediction.link_budget.tx_power_dbm)}{" "}
                    {prediction.units.tx_power_dbm}
                  </td>
                </tr>
                <tr>
                  <td>TX antenna gain</td>
                  <td>
                    {formatFixed(prediction.link_budget.tx_antenna_gain_dbi)}{" "}
                    {prediction.units.antenna_gain_dbi}
                  </td>
                </tr>
                <tr>
                  <td>RX antenna gain</td>
                  <td>
                    {formatFixed(prediction.link_budget.rx_antenna_gain_dbi)}{" "}
                    {prediction.units.antenna_gain_dbi}
                  </td>
                </tr>
                <tr>
                  <td>Propagation path loss</td>
                  <td>
                    -{formatFixed(prediction.link_budget.path_loss_db)}{" "}
                    {prediction.units.path_loss_db}
                  </td>
                </tr>
                <tr>
                  <td>Additional system / feedline losses</td>
                  <td>
                    -{formatFixed(prediction.link_budget.additional_losses_db)}{" "}
                    {prediction.units.additional_losses_db}
                  </td>
                </tr>
                <tr>
                  <td>
                    <strong>Theoretical received power</strong>
                  </td>
                  <td>
                    <strong>
                      {formatFixed(prediction.link_budget.received_power_dbm)}{" "}
                      {prediction.units.received_power_dbm}
                    </strong>
                  </td>
                </tr>
              </tbody>
            </table>
          ) : activeTab === "analysis" ? (
            <DistanceExplorer key={`${prediction.model.model_id}-${prediction.distance_m}`} prediction={prediction} />
          ) : (
            <div>
              <h3>Assumptions</h3>
              <ul className="se-list">
                {prediction.assumptions.map((assumption) => (
                  <li key={assumption}>{assumption}</li>
                ))}
              </ul>

              {modelCapabilities && modelCapabilities.limitations.length > 0 && (
                <>
                  <h3>Model limitations</h3>
                  <ul className="se-list">
                    {modelCapabilities.limitations.map((limitation) => (
                      <li key={limitation}>{limitation}</li>
                    ))}
                  </ul>
                </>
              )}

              {Object.keys(prediction.parameters_used).length > 0 && (
                <>
                  <h3>Effective parameters used</h3>
                  <table className="se-table">
                    <tbody>
                      {Object.entries(prediction.parameters_used).map(([key, val]) => (
                        <tr key={key}>
                          <td>{key}</td>
                          <td>{String(val)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </>
              )}

              <h3>Explicitly unsupported metrics (v0.1)</h3>
              <table className="se-table">
                <thead>
                  <tr>
                    <th>Metric</th>
                    <th>Status &amp; rationale</th>
                  </tr>
                </thead>
                <tbody>
                  {prediction.unsupported_metrics.map((metric) => (
                    <tr key={metric.name}>
                      <td>{metric.name}</td>
                      <td>Unsupported — {metric.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="se-toolbar se-toolbar--compact" style={{ marginTop: 14 }}>
          <button
            type="button"
            disabled={!hasValidResult}
            onClick={() => {
              if (prediction) {
                downloadJson("solaraecho-prediction-v0.1.json", prediction);
              }
            }}
          >
            Export prediction JSON
          </button>
        </div>
      </section>

      <section className="se-panel" aria-label="Experiment comparison">
        <div className="se-toolbar">
          <div>
            <small className="se-eyebrow" style={{ margin: 0 }}>
              04 / SCENARIO COMPARISON
            </small>
            <h2 style={{ margin: "4px 0 0" }}>Compare analytical scenarios (A vs B)</h2>
          </div>
          <div className="se-toolbar se-toolbar--compact" style={{ marginTop: 0 }}>
            <button type="button" disabled={!hasValidResult} onClick={onCaptureBaseline}>
              Capture baseline A
            </button>
            <button type="button" disabled={!hasValidResult} onClick={onCaptureTrial}>
              Capture trial B
            </button>
            <button
              type="button"
              disabled={!baselineSnapshot && !trialSnapshot}
              onClick={onClearComparison}
            >
              Clear
            </button>
          </div>
        </div>

        <p className="se-muted">
          A:{" "}
          {baselineSnapshot
            ? `${baselineSnapshot.response.model.model_id} v${baselineSnapshot.response.model.version}`
            : "Not captured"}{" "}
          · B:{" "}
          {trialSnapshot
            ? `${trialSnapshot.response.model.model_id} v${trialSnapshot.response.model.version}`
            : "Not captured"}
        </p>

        {(
          [
            ["Frequency", "frequency_mhz", "MHz"],
            ["Distance", "distance_km", "km"],
            ["Path loss", "path_loss_db", "dB"],
            ["Received power", "received_power_dbm", "dBm"],
          ] as const
        ).map(([label, key, unit]) => {
          const valA = baselineSnapshot?.response[key] ?? null;
          const valB = trialSnapshot?.response[key] ?? null;
          const delta = valA !== null && valB !== null ? valB - valA : null;
          return (
            <div key={key}>
              <small className="se-muted">
                {label} ({unit})
              </small>
              <div className="se-compare-grid">
                <div className="se-compare-cell">
                  <small className="se-muted">A</small>
                  <strong>{valA !== null ? formatFixed(valA) : "—"}</strong>
                </div>
                <div className="se-compare-cell">
                  <small className="se-muted">B</small>
                  <strong>{valB !== null ? formatFixed(valB) : "—"}</strong>
                </div>
                <div className="se-compare-cell">
                  <small className="se-muted">Δ B − A</small>
                  <strong>{delta !== null ? formatFixed(delta) : "—"}</strong>
                </div>
              </div>
            </div>
          );
        })}

        <button
          type="button"
          disabled={!baselineSnapshot || !trialSnapshot}
          onClick={() => {
            if (baselineSnapshot && trialSnapshot) {
              downloadJson("solaraecho-comparison-v0.1.json", {
                schema_version: "0.1",
                baseline: baselineSnapshot.response,
                trial: trialSnapshot.response,
              });
            }
          }}
        >
          Export comparison JSON
        </button>
      </section>
    </>
  );
}
