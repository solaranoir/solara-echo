import type { PredictionResponse } from "../types";
import { formatFixed } from "../units";

export interface SignalJourneyProps {
  prediction: PredictionResponse | null;
  txFeedlineLossDb: number;
  rxFeedlineLossDb: number;
  isStale: boolean;
}

/**
 * Six-stage cumulative RF signal journey visualization (DF-031, Prototype v4).
 */
export function SignalJourney({
  prediction,
  txFeedlineLossDb,
  rxFeedlineLossDb,
  isStale,
}: SignalJourneyProps) {
  if (!prediction || isStale) {
    return (
      <div className="se-journey-visual">
        <div className="se-toolbar">
          <small className="se-muted">SIGNAL JOURNEY / cumulative dBm</small>
          <img
            src="/assets/solaraecho/signal-journey.svg"
            alt=""
            aria-hidden="true"
            style={{ height: 24 }}
          />
        </div>
        <p className="se-muted" style={{ margin: "8px 0 0" }}>
          {isStale
            ? "Scenario changed — run prediction to update the cumulative RF link trace."
            : "Run a prediction to trace cumulative signal power from TX output to RX input."}
        </p>
      </div>
    );
  }

  const { link_budget: budget } = prediction;
  const totalFeedline = txFeedlineLossDb + rxFeedlineLossDb;
  const txLoss =
    Math.abs(totalFeedline - budget.additional_losses_db) < 1e-6
      ? txFeedlineLossDb
      : budget.additional_losses_db;
  const rxLoss =
    Math.abs(totalFeedline - budget.additional_losses_db) < 1e-6 ? rxFeedlineLossDb : 0;

  const afterTxFeedline = budget.tx_power_dbm - txLoss;
  const eirp = afterTxFeedline + budget.tx_antenna_gain_dbi;
  const isotropicRx = eirp - budget.path_loss_db;
  const afterRxGain = isotropicRx + budget.rx_antenna_gain_dbi;
  const rxInput = afterRxGain - rxLoss;

  const stages: readonly { label: string; value: number }[] = [
    { label: "TX output", value: budget.tx_power_dbm },
    { label: "TX feedline", value: afterTxFeedline },
    { label: "EIRP", value: eirp },
    { label: "Isotropic RX", value: isotropicRx },
    { label: "RX gain", value: afterRxGain },
    { label: "RX input", value: rxInput },
  ];

  const values = stages.map((stage) => stage.value);
  const lo = Math.min(...values) - 5;
  const hi = Math.max(...values) + 5;
  const span = Math.max(hi - lo, 1);
  const yFor = (val: number) => 35 + ((hi - val) / span) * 110;
  const xFor = (idx: number) => 65 + idx * 134;

  const summaryCards: readonly { label: string; value: number; unit: string; rx?: boolean }[] = [
    { label: "TX output", value: budget.tx_power_dbm, unit: "dBm" },
    { label: "TX EIRP", value: eirp, unit: "dBm" },
    { label: "Path loss", value: budget.path_loss_db, unit: "dB" },
    { label: "RX input", value: budget.received_power_dbm, unit: "dBm", rx: true },
  ];

  return (
    <div>
      <div className="se-journey-visual">
        <svg
          viewBox="0 0 800 195"
          role="img"
          aria-label="Six-stage cumulative power through the analytical RF link in dBm"
        >
          <text x="12" y="16" fill="#a4b8c5" fontSize="12">
            SIGNAL JOURNEY / cumulative dBm
          </text>
          {stages.map((stage, index) => {
            const prev = index > 0 ? stages[index - 1] : undefined;
            const x = xFor(index);
            const y = yFor(stage.value);
            return (
              <g key={stage.label}>
                {prev && (
                  <path
                    d={`M${xFor(index - 1)} ${yFor(prev.value)}H${x}V${y}`}
                    stroke={stage.value < prev.value ? "#d9ad65" : "#53c9b5"}
                    strokeWidth="3"
                    fill="none"
                  />
                )}
                <circle cx={x} cy={y} r="5" fill="#e8eff1" />
                <text x={x} y={y - 10} fill="#e8eff1" fontSize="12" textAnchor="middle">
                  {formatFixed(stage.value)}
                </text>
                <text x={x} y="176" fill="#a4b8c5" fontSize="11" textAnchor="middle">
                  {stage.label}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      <div className="se-journey-cards" aria-label="Signal journey summary">
        {summaryCards.map((card) => (
          <div
            key={card.label}
            className={card.rx ? "se-journey-card se-journey-card--rx" : "se-journey-card"}
          >
            <small className="se-muted">{card.label}</small>
            <strong>{formatFixed(card.value)}</strong>
            <small className="se-muted">{card.unit}</small>
          </div>
        ))}
      </div>
    </div>
  );
}
