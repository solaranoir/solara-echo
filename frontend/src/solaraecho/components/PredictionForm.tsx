import type { FormEvent } from "react";

import { BAND_PRESETS, TUNING_STEPS } from "../scenarios";
import type { ModelCapabilities, PlacementTarget, ScenarioFormState } from "../types";
import { formatFixed, wattsToDbm } from "../units";
import { RotaryDial } from "./RotaryDial";

export interface PredictionFormProps {
  state: ScenarioFormState;
  models: readonly ModelCapabilities[];
  modelsLoading: boolean;
  modelsError: string | null;
  placementTarget: PlacementTarget;
  liveMode: boolean;
  isSubmitting: boolean;
  fieldErrors: Record<string, string>;
  errorMessage: string | null;
  onChange: (patch: Partial<ScenarioFormState>) => void;
  onSelectPlacement: (target: PlacementTarget) => void;
  onToggleLiveMode: (enabled: boolean) => void;
  onSubmit: () => void;
  onSwapStations: () => void;
  onReset: () => void;
}

const MODEL_ASSET_MAP: Record<string, string> = {
  fspl: "/assets/solaraecho/model-fspl.svg",
  log_distance: "/assets/solaraecho/model-log-distance.svg",
};

const FALLBACK_MODELS: readonly { id: string; name: string; subtitle: string }[] = [
  { id: "fspl", name: "Free space", subtitle: "Ideal baseline" },
  { id: "log_distance", name: "Log-distance", subtitle: "Custom attenuation" },
];

export function PredictionForm({
  state,
  models,
  modelsLoading,
  modelsError,
  placementTarget,
  liveMode,
  isSubmitting,
  fieldErrors,
  errorMessage,
  onChange,
  onSelectPlacement,
  onToggleLiveMode,
  onSubmit,
  onSwapStations,
  onReset,
}: PredictionFormProps) {
  const freqNum = Number(state.frequencyMhz);
  const powerNum = Number(state.txPowerWatts);
  const txGainNum = Number(state.txGainDbi);
  const rxGainNum = Number(state.rxGainDbi);
  const powerDbmDisplay =
    Number.isFinite(powerNum) && powerNum > 0 ? `${formatFixed(wattsToDbm(powerNum))} dBm` : "—";
  const powerSliderValue =
    Number.isFinite(powerNum) && powerNum > 0
      ? Math.log10(Math.max(0.1, Math.min(100, powerNum)))
      : 0;

  const modelChoices =
    models.length > 0
      ? models.map((m) => ({
          id: m.model_id,
          name: m.model_id === "fspl" ? "Free space" : m.display_name,
          subtitle: `v${m.version} · ${m.category === "analytical_physics" ? "Ideal baseline" : "Custom attenuation"}`,
        }))
      : FALLBACK_MODELS;

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onSubmit();
  };

  const adjustFrequency = (delta: number) => {
    const base = Number.isFinite(freqNum) ? freqNum : 146.52;
    const next = Math.max(0.001, Number((base + delta).toFixed(6)));
    onChange({ frequencyMhz: String(next) });
  };

  return (
    <aside className="se-panel se-console" aria-label="Link configuration console">
      <div className="se-eyebrow">01 / SIGNAL CONTROL</div>
      <h2>Configure your link</h2>

      <form onSubmit={handleSubmit} noValidate>
        <div className="se-tuner">
          <label className="se-field" htmlFor="se-frequency-mhz">
            OPERATING FREQUENCY · MHz
            <input
              id="se-frequency-mhz"
              className="se-tuner-input"
              type="number"
              step="any"
              min="0.001"
              value={state.frequencyMhz}
              aria-invalid={Boolean(fieldErrors.frequencyMhz)}
              onChange={(event) => onChange({ frequencyMhz: event.target.value })}
            />
          </label>
          {fieldErrors.frequencyMhz && (
            <span className="se-field-error">{fieldErrors.frequencyMhz}</span>
          )}
          <div className="se-ruler" aria-hidden="true" />

          <div className="se-dial-row">
            <RotaryDial
              id="se-freq-dial"
              label="Frequency tuning dial (MHz)"
              value={Number.isFinite(freqNum) ? freqNum : 146.52}
              min={1}
              max={6000}
              step={state.tuningStepMhz}
              accentColor="#53c9b5"
              continuous
              onChange={(next) => onChange({ frequencyMhz: String(next) })}
            />
            <div className="se-tune-opts">
              <label className="se-field" htmlFor="se-tuning-step">
                TUNING STEP
                <select
                  id="se-tuning-step"
                  value={state.tuningStepMhz}
                  onChange={(event) => onChange({ tuningStepMhz: Number(event.target.value) })}
                >
                  {TUNING_STEPS.map((option) => (
                    <option key={option.label} value={option.stepMhz}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
              <div className="se-toolbar se-toolbar--compact">
                <button
                  type="button"
                  aria-label="Decrease frequency"
                  onClick={() => adjustFrequency(-state.tuningStepMhz)}
                >
                  −
                </button>
                <button
                  type="button"
                  aria-label="Increase frequency"
                  onClick={() => adjustFrequency(state.tuningStepMhz)}
                >
                  +
                </button>
              </div>
            </div>
          </div>

          <div className="se-band-row" role="group" aria-label="Band frequency presets">
            {BAND_PRESETS.map((preset) => {
              const isActive = Number(preset.frequencyMhz) === freqNum;
              return (
                <button
                  key={preset.label}
                  type="button"
                  className={isActive ? "se-btn-active" : undefined}
                  aria-pressed={isActive}
                  onClick={() => onChange({ frequencyMhz: preset.frequencyMhz })}
                >
                  {preset.label}
                </button>
              );
            })}
          </div>
        </div>

        <div className="se-instrument">
          <div className="se-eyebrow">TRANSMIT POWER</div>
          <div className="se-readout">
            <div>
              <output htmlFor="se-power-watts">
                {Number.isFinite(powerNum) && powerNum > 0
                  ? Number(powerNum.toPrecision(4))
                  : "—"}
              </output>{" "}
              <span>W</span>
            </div>
            <span className="se-readout-secondary">{powerDbmDisplay}</span>
          </div>
          <input
            aria-label="Transmit power logarithmic slider"
            type="range"
            min="-1"
            max="2"
            step="0.01"
            value={powerSliderValue}
            onChange={(event) => {
              const watts = Number(Math.pow(10, Number(event.target.value)).toPrecision(4));
              onChange({ txPowerWatts: String(watts) });
            }}
          />
          <div className="se-scale" aria-hidden="true">
            <span>0.1 W</span>
            <span>1 W</span>
            <span>10 W</span>
            <span>100 W</span>
          </div>
          <details className="se-details" open={Boolean(fieldErrors.txPowerWatts)}>
            <summary>Exact transmit power</summary>
            <label className="se-field" htmlFor="se-power-watts">
              Transmit power (W)
              <input
                id="se-power-watts"
                type="number"
                step="any"
                min="0.000001"
                value={state.txPowerWatts}
                aria-invalid={Boolean(fieldErrors.txPowerWatts)}
                onChange={(event) => onChange({ txPowerWatts: event.target.value })}
              />
            </label>
            {fieldErrors.txPowerWatts && (
              <span className="se-field-error">{fieldErrors.txPowerWatts}</span>
            )}
          </details>
        </div>

        <div className="se-eyebrow">02 / STATION PAIR</div>
        <div className="se-station">
          <img
            className="se-station-icon"
            src="/assets/solaraecho/tx-marker.svg"
            alt=""
            aria-hidden="true"
          />
          <div className="se-station-info">
            <strong>Transmitter (TX)</strong>
            <span className="se-station-coords">
              {state.txLatitude}°, {state.txLongitude}°
            </span>
          </div>
          <button
            type="button"
            className={placementTarget === "tx" ? "se-btn-active" : undefined}
            aria-pressed={placementTarget === "tx"}
            onClick={() => onSelectPlacement("tx")}
          >
            Place TX
          </button>
        </div>

        <details
          className="se-details"
          open={Boolean(
            fieldErrors.txLatitude ||
              fieldErrors.txLongitude ||
              fieldErrors.txGainDbi ||
              fieldErrors.txFeedlineLossDb ||
              fieldErrors.coordinates,
          )}
        >
          <summary>TX coordinates &amp; RF settings</summary>
          <div className="se-pair">
            <label className="se-field" htmlFor="se-tx-lat">
              TX Latitude (°)
              <input
                id="se-tx-lat"
                type="number"
                step="any"
                min="-90"
                max="90"
                value={state.txLatitude}
                aria-invalid={Boolean(fieldErrors.txLatitude)}
                onChange={(event) => onChange({ txLatitude: event.target.value })}
              />
            </label>
            <label className="se-field" htmlFor="se-tx-lon">
              TX Longitude (°)
              <input
                id="se-tx-lon"
                type="number"
                step="any"
                min="-180"
                max="180"
                value={state.txLongitude}
                aria-invalid={Boolean(fieldErrors.txLongitude)}
                onChange={(event) => onChange({ txLongitude: event.target.value })}
              />
            </label>
            <label className="se-field" htmlFor="se-tx-gain">
              TX Gain (dBi)
              <input
                id="se-tx-gain"
                type="number"
                step="any"
                value={state.txGainDbi}
                aria-invalid={Boolean(fieldErrors.txGainDbi)}
                onChange={(event) => onChange({ txGainDbi: event.target.value })}
              />
            </label>
            <label className="se-field" htmlFor="se-tx-loss">
              TX Feedline loss (dB)
              <input
                id="se-tx-loss"
                type="number"
                step="any"
                min="0"
                value={state.txFeedlineLossDb}
                aria-invalid={Boolean(fieldErrors.txFeedlineLossDb)}
                onChange={(event) => onChange({ txFeedlineLossDb: event.target.value })}
              />
            </label>
          </div>
          {fieldErrors.txLatitude && (
            <span className="se-field-error">{fieldErrors.txLatitude}</span>
          )}
          {fieldErrors.txLongitude && (
            <span className="se-field-error">{fieldErrors.txLongitude}</span>
          )}
          {fieldErrors.txFeedlineLossDb && (
            <span className="se-field-error">{fieldErrors.txFeedlineLossDb}</span>
          )}
        </details>

        <div className="se-station">
          <img
            className="se-station-icon"
            src="/assets/solaraecho/rx-marker.svg"
            alt=""
            aria-hidden="true"
          />
          <div className="se-station-info">
            <strong>Receiver (RX)</strong>
            <span className="se-station-coords">
              {state.rxLatitude}°, {state.rxLongitude}°
            </span>
          </div>
          <button
            type="button"
            className={placementTarget === "rx" ? "se-btn-active--rx" : undefined}
            aria-pressed={placementTarget === "rx"}
            onClick={() => onSelectPlacement("rx")}
          >
            Place RX
          </button>
        </div>

        <details
          className="se-details"
          open={Boolean(
            fieldErrors.rxLatitude ||
              fieldErrors.rxLongitude ||
              fieldErrors.rxGainDbi ||
              fieldErrors.rxFeedlineLossDb ||
              fieldErrors.coordinates,
          )}
        >
          <summary>RX coordinates &amp; RF settings</summary>
          <div className="se-pair">
            <label className="se-field" htmlFor="se-rx-lat">
              RX Latitude (°)
              <input
                id="se-rx-lat"
                type="number"
                step="any"
                min="-90"
                max="90"
                value={state.rxLatitude}
                aria-invalid={Boolean(fieldErrors.rxLatitude)}
                onChange={(event) => onChange({ rxLatitude: event.target.value })}
              />
            </label>
            <label className="se-field" htmlFor="se-rx-lon">
              RX Longitude (°)
              <input
                id="se-rx-lon"
                type="number"
                step="any"
                min="-180"
                max="180"
                value={state.rxLongitude}
                aria-invalid={Boolean(fieldErrors.rxLongitude)}
                onChange={(event) => onChange({ rxLongitude: event.target.value })}
              />
            </label>
            <label className="se-field" htmlFor="se-rx-gain">
              RX Gain (dBi)
              <input
                id="se-rx-gain"
                type="number"
                step="any"
                value={state.rxGainDbi}
                aria-invalid={Boolean(fieldErrors.rxGainDbi)}
                onChange={(event) => onChange({ rxGainDbi: event.target.value })}
              />
            </label>
            <label className="se-field" htmlFor="se-rx-loss">
              RX Feedline loss (dB)
              <input
                id="se-rx-loss"
                type="number"
                step="any"
                min="0"
                value={state.rxFeedlineLossDb}
                aria-invalid={Boolean(fieldErrors.rxFeedlineLossDb)}
                onChange={(event) => onChange({ rxFeedlineLossDb: event.target.value })}
              />
            </label>
          </div>
          {fieldErrors.rxLatitude && (
            <span className="se-field-error">{fieldErrors.rxLatitude}</span>
          )}
          {fieldErrors.rxLongitude && (
            <span className="se-field-error">{fieldErrors.rxLongitude}</span>
          )}
          {fieldErrors.rxFeedlineLossDb && (
            <span className="se-field-error">{fieldErrors.rxFeedlineLossDb}</span>
          )}
          {fieldErrors.coordinates && (
            <span className="se-field-error">{fieldErrors.coordinates}</span>
          )}
        </details>

        <div className="se-eyebrow">ANTENNA GAIN · dBi</div>
        <div className="se-gain-bank">
          <div className="se-gain-unit">
            <RotaryDial
              id="se-tx-gain-dial"
              label="Transmitter antenna gain (dBi)"
              value={Number.isFinite(txGainNum) ? txGainNum : 0}
              min={-20}
              max={30}
              step={0.5}
              accentColor="#53c9b5"
              small
              onChange={(next) => onChange({ txGainDbi: String(next) })}
            />
            <output htmlFor="se-tx-gain">
              {Number.isFinite(txGainNum) ? txGainNum.toFixed(1) : "—"}
            </output>
            <small className="se-muted">TX GAIN</small>
          </div>
          <div className="se-gain-unit se-gain-unit--rx">
            <RotaryDial
              id="se-rx-gain-dial"
              label="Receiver antenna gain (dBi)"
              value={Number.isFinite(rxGainNum) ? rxGainNum : 0}
              min={-20}
              max={30}
              step={0.5}
              accentColor="#d9ad65"
              small
              onChange={(next) => onChange({ rxGainDbi: String(next) })}
            />
            <output htmlFor="se-rx-gain">
              {Number.isFinite(rxGainNum) ? rxGainNum.toFixed(1) : "—"}
            </output>
            <small className="se-muted">RX GAIN</small>
          </div>
        </div>

        <div className="se-eyebrow">03 / PROPAGATION MODEL</div>
        {modelsLoading && <p className="se-muted">Loading model registry…</p>}
        {modelsError && (
          <p className="se-field-error" role="status">
            Model discovery unavailable ({modelsError}); showing default v0.1 choices.
          </p>
        )}

        <div className="se-model-cards" role="group" aria-label="Propagation model selection">
          {modelChoices.map((choice) => {
            const selected = state.modelId === choice.id;
            const iconSrc = MODEL_ASSET_MAP[choice.id] ?? "/assets/solaraecho/model-fspl.svg";
            return (
              <button
                key={choice.id}
                type="button"
                className={selected ? "se-model-card se-btn-active" : "se-model-card"}
                aria-pressed={selected}
                onClick={() => onChange({ modelId: choice.id })}
              >
                <img src={iconSrc} alt="" aria-hidden="true" />
                <strong>{choice.name}</strong>
                <small>{choice.subtitle}</small>
              </button>
            );
          })}
        </div>

        {state.modelId === "log_distance" && (
          <div className="se-model-params" aria-label="Log-distance model parameters">
            <label className="se-field" htmlFor="se-ref-distance">
              Reference distance d₀ (m)
              <input
                id="se-ref-distance"
                type="number"
                step="any"
                min="0.001"
                value={state.referenceDistanceM}
                aria-invalid={Boolean(fieldErrors.referenceDistanceM)}
                onChange={(event) => onChange({ referenceDistanceM: event.target.value })}
              />
            </label>
            {fieldErrors.referenceDistanceM && (
              <span className="se-field-error">{fieldErrors.referenceDistanceM}</span>
            )}

            <label className="se-field" htmlFor="se-ref-loss">
              Reference loss L(d₀) (dB)
              <input
                id="se-ref-loss"
                type="number"
                step="any"
                value={state.referenceLossDb}
                aria-invalid={Boolean(fieldErrors.referenceLossDb)}
                onChange={(event) => onChange({ referenceLossDb: event.target.value })}
              />
            </label>
            {fieldErrors.referenceLossDb && (
              <span className="se-field-error">{fieldErrors.referenceLossDb}</span>
            )}

            <label className="se-field" htmlFor="se-exponent">
              Path-loss exponent n
              <input
                id="se-exponent"
                type="number"
                step="any"
                min="0.01"
                value={state.pathLossExponent}
                aria-invalid={Boolean(fieldErrors.pathLossExponent)}
                onChange={(event) => onChange({ pathLossExponent: event.target.value })}
              />
            </label>
            {fieldErrors.pathLossExponent && (
              <span className="se-field-error">{fieldErrors.pathLossExponent}</span>
            )}

            <div className="se-pair">
              <label className="se-field" htmlFor="se-shadowing-std">
                Shadowing σ (dB)
                <input
                  id="se-shadowing-std"
                  type="number"
                  step="any"
                  min="0"
                  value={state.shadowingStdDb}
                  aria-invalid={Boolean(fieldErrors.shadowingStdDb)}
                  onChange={(event) => onChange({ shadowingStdDb: event.target.value })}
                />
              </label>
              <label className="se-field" htmlFor="se-random-seed">
                Random seed
                <input
                  id="se-random-seed"
                  type="number"
                  step="1"
                  placeholder="Optional"
                  value={state.randomSeed}
                  aria-invalid={Boolean(fieldErrors.randomSeed)}
                  onChange={(event) => onChange({ randomSeed: event.target.value })}
                />
              </label>
            </div>
            {fieldErrors.shadowingStdDb && (
              <span className="se-field-error">{fieldErrors.shadowingStdDb}</span>
            )}
            {fieldErrors.randomSeed && (
              <span className="se-field-error">{fieldErrors.randomSeed}</span>
            )}
          </div>
        )}

        <label className="se-live-toggle">
          <input
            type="checkbox"
            checked={liveMode}
            onChange={(event) => onToggleLiveMode(event.target.checked)}
          />
          Live debounced prediction mode
        </label>

        <button className="se-btn-primary" type="submit" disabled={isSubmitting}>
          {isSubmitting ? "Calculating…" : "Run prediction ↗"}
        </button>

        <div className="se-toolbar se-toolbar--compact">
          <button type="button" onClick={onSwapStations}>
            ⇄ Swap stations
          </button>
          <button type="button" onClick={onReset}>
            Reset demo
          </button>
        </div>

        {errorMessage && (
          <p className="se-error-banner" role="alert">
            {errorMessage}
          </p>
        )}
      </form>
    </aside>
  );
}
