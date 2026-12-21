import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  fetchSolaraEchoModels,
  runSolaraEchoPrediction,
  SolaraEchoApiError,
} from "../api/solaraecho";
import { AppNav } from "../AppNav";
import { GeometricPathView } from "./components/GeometricPathView";
import { PredictionForm } from "./components/PredictionForm";
import { ResultsPanel } from "./components/ResultsPanel";
import { DEFAULT_SCENARIO, DEMONSTRATION_SCENARIOS } from "./scenarios";
import "./solaraecho.css";
import type {
  ExperimentSnapshot,
  GeographicCoordinates,
  ModelCapabilities,
  PlacementTarget,
  PredictionFreshness,
  PredictionResponse,
  ScenarioFormState,
} from "./types";
import { validateScenario } from "./validation";

export interface SolaraEchoViewProps {
  apiBaseUrl?: string;
  fetchImpl?: typeof fetch;
}

function parseCoords(latStr: string, lonStr: string): GeographicCoordinates | null {
  const latitude = Number(latStr.trim());
  const longitude = Number(lonStr.trim());
  if (
    !latStr.trim() ||
    !lonStr.trim() ||
    !Number.isFinite(latitude) ||
    !Number.isFinite(longitude) ||
    latitude < -90 ||
    latitude > 90 ||
    longitude < -180 ||
    longitude > 180
  ) {
    return null;
  }
  return { latitude, longitude };
}

/**
 * SolaraEcho v0.1 Terrestrial Propagation Observatory workspace.
 *
 * Implements revision-protected backend predictions (DF-044, DF-048), editable
 * demonstration scenarios (DF-014, DF-040), observatory focus mode (DF-012),
 * dark-first / light-ready theming (DF-006), geometric path visualization,
 * signal journey, model transparency, and A/B scenario comparison.
 */
export function SolaraEchoView({ apiBaseUrl, fetchImpl }: SolaraEchoViewProps) {
  const [formState, setFormState] = useState<ScenarioFormState>(() => ({ ...DEFAULT_SCENARIO }));
  const [models, setModels] = useState<ModelCapabilities[]>([]);
  const [modelsLoading, setModelsLoading] = useState(true);
  const [modelsError, setModelsError] = useState<string | null>(null);
  const [placementTarget, setPlacementTarget] = useState<PlacementTarget>("tx");
  const [liveMode, setLiveMode] = useState(false);
  const [observatoryMode, setObservatoryMode] = useState(false);
  const [theme, setTheme] = useState<"dark" | "light">("dark");

  const [freshness, setFreshness] = useState<PredictionFreshness>("idle");
  const [prediction, setPrediction] = useState<PredictionResponse | null>(null);
  const [lastFeedlineLosses, setLastFeedlineLosses] = useState<{ tx: number; rx: number }>({
    tx: 0,
    rx: 0,
  });
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

  const [baselineSnapshot, setBaselineSnapshot] = useState<ExperimentSnapshot | null>(null);
  const [trialSnapshot, setTrialSnapshot] = useState<ExperimentSnapshot | null>(null);

  const revisionRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && observatoryMode) {
        setObservatoryMode(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [observatoryMode]);

  useEffect(() => {
    const controller = new AbortController();
    setModelsLoading(true);
    setModelsError(null);

    fetchSolaraEchoModels({
      baseUrl: apiBaseUrl,
      fetchImpl,
      signal: controller.signal,
    })
      .then((discovery) => {
        setModels(discovery.models);
        setModelsLoading(false);
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
        const message =
          error instanceof Error ? error.message : "Unable to load propagation models.";
        setModelsError(message);
        setModelsLoading(false);
      });

    return () => controller.abort();
  }, [apiBaseUrl, fetchImpl]);

  const executePrediction = useCallback(
    async (candidateState: ScenarioFormState) => {
      const validation = validateScenario(candidateState);
      if (!validation.ok || !validation.payload) {
        abortRef.current?.abort();
        setFieldErrors(validation.fieldErrors);
        setErrorMessage(validation.summaryError ?? "Fix invalid inputs before running prediction.");
        setPrediction(null);
        setFreshness("error");
        return;
      }

      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      const revision = revisionRef.current + 1;
      revisionRef.current = revision;

      setFieldErrors({});
      setErrorMessage(null);
      setFreshness("loading");

      try {
        const response = await runSolaraEchoPrediction(validation.payload, {
          baseUrl: apiBaseUrl,
          fetchImpl,
          signal: controller.signal,
        });
        if (revisionRef.current !== revision) {
          return;
        }
        setPrediction(response);
        setLastFeedlineLosses({
          tx: validation.txFeedlineLossDb,
          rx: validation.rxFeedlineLossDb,
        });
        setFreshness("fresh");
      } catch (error: unknown) {
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
        if (revisionRef.current !== revision) {
          return;
        }
        const message =
          error instanceof SolaraEchoApiError
            ? error.code
              ? `${error.message} (${error.code})`
              : error.message
            : error instanceof Error
              ? error.message
              : "Prediction request failed.";
        setPrediction(null);
        setErrorMessage(message);
        setFreshness("error");
      }
    },
    [apiBaseUrl, fetchImpl],
  );

  useEffect(() => {
    if (!liveMode) {
      return;
    }
    const timer = window.setTimeout(() => {
      void executePrediction(formState);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [liveMode, formState, executePrediction]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const txCoords = useMemo(
    () => parseCoords(formState.txLatitude, formState.txLongitude),
    [formState.txLatitude, formState.txLongitude],
  );
  const rxCoords = useMemo(
    () => parseCoords(formState.rxLatitude, formState.rxLongitude),
    [formState.rxLatitude, formState.rxLongitude],
  );

  const activeModelCapabilities = useMemo(
    () =>
      models.find(
        (item) =>
          item.model_id === (prediction?.model.model_id ?? formState.modelId),
      ) ?? null,
    [models, prediction?.model.model_id, formState.modelId],
  );

  const handleFormChange = (patch: Partial<ScenarioFormState>) => {
    setFormState((prev) => ({ ...prev, ...patch }));
    setFieldErrors({});
    setErrorMessage(null);
    setFreshness((prev) => (prev === "fresh" ? "stale" : prev === "error" ? "idle" : prev));
  };

  const handlePlaceCoordinate = (target: PlacementTarget, coords: GeographicCoordinates) => {
    if (target === "tx") {
      handleFormChange({
        txLatitude: String(coords.latitude),
        txLongitude: String(coords.longitude),
      });
    } else {
      handleFormChange({
        rxLatitude: String(coords.latitude),
        rxLongitude: String(coords.longitude),
      });
    }
  };

  const handleSwapStations = () => {
    handleFormChange({
      txLatitude: formState.rxLatitude,
      txLongitude: formState.rxLongitude,
      rxLatitude: formState.txLatitude,
      rxLongitude: formState.txLongitude,
    });
  };

  const handleReset = () => {
    abortRef.current?.abort();
    setFormState({ ...DEFAULT_SCENARIO });
    setFieldErrors({});
    setErrorMessage(null);
    setPrediction(null);
    setFreshness("idle");
  };

  const handleLoadScenario = (scenarioId: string) => {
    const found = DEMONSTRATION_SCENARIOS.find((item) => item.id === scenarioId);
    if (!found) {
      return;
    }
    abortRef.current?.abort();
    setFormState({ ...found.state });
    setFieldErrors({});
    setErrorMessage(null);
    setPrediction(null);
    setFreshness("idle");
  };

  const captureSnapshot = (): ExperimentSnapshot | null => {
    if (freshness !== "fresh" || !prediction) {
      return null;
    }
    return {
      capturedAtIso: new Date().toISOString(),
      txFeedlineLossDb: lastFeedlineLosses.tx,
      rxFeedlineLossDb: lastFeedlineLosses.rx,
      response: prediction,
    };
  };

  return (
    <div className={observatoryMode ? "se-shell se-shell--observatory" : "se-shell"}>
      <header className="se-header">
        <div className="se-brand">
          <small>RADIO ATLAS / RESEARCH INSTRUMENTS</small>
          <h1>SOLARAECHO</h1>
          <small>Explore the space between stations.</small>
        </div>

        <div className="se-header-tools">
          <AppNav current="solaraecho" />
          <label className="se-muted" htmlFor="se-scenario-select">
            Demo scenario
            <select
              id="se-scenario-select"
              aria-label="Load demonstration scenario"
              defaultValue=""
              onChange={(event) => {
                if (event.target.value) {
                  handleLoadScenario(event.target.value);
                }
              }}
            >
              <option value="">Choose scenario…</option>
              {DEMONSTRATION_SCENARIOS.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.id}: {item.title}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            aria-pressed={theme === "light"}
            onClick={() => setTheme((prev) => (prev === "dark" ? "light" : "dark"))}
          >
            {theme === "dark" ? "Light theme" : "Dark theme"}
          </button>
          <button
            type="button"
            aria-pressed={observatoryMode}
            onClick={() => setObservatoryMode((prev) => !prev)}
          >
            {observatoryMode ? "↙ Exit observatory" : "⛶ Observatory mode"}
          </button>
        </div>
      </header>

      <main className="se-main">
        <PredictionForm
          state={formState}
          models={models}
          modelsLoading={modelsLoading}
          modelsError={modelsError}
          placementTarget={placementTarget}
          liveMode={liveMode}
          isSubmitting={freshness === "loading"}
          fieldErrors={fieldErrors}
          errorMessage={errorMessage}
          onChange={handleFormChange}
          onSelectPlacement={setPlacementTarget}
          onToggleLiveMode={setLiveMode}
          onSubmit={() => {
            void executePrediction(formState);
          }}
          onSwapStations={handleSwapStations}
          onReset={handleReset}
        />

        <div className="se-workspace">
          <GeometricPathView
            tx={txCoords}
            rx={rxCoords}
            authoritativeDistanceKm={freshness === "fresh" && prediction ? prediction.distance_km : null}
            placementTarget={placementTarget}
            onSelectPlacement={setPlacementTarget}
            onPlaceCoordinate={handlePlaceCoordinate}
          />

          <ResultsPanel
            prediction={prediction}
            modelCapabilities={activeModelCapabilities}
            freshness={freshness}
            txFeedlineLossDb={lastFeedlineLosses.tx}
            rxFeedlineLossDb={lastFeedlineLosses.rx}
            baselineSnapshot={baselineSnapshot}
            trialSnapshot={trialSnapshot}
            onCaptureBaseline={() => {
              const snap = captureSnapshot();
              if (snap) {
                setBaselineSnapshot(snap);
              }
            }}
            onCaptureTrial={() => {
              const snap = captureSnapshot();
              if (snap) {
                setTrialSnapshot(snap);
              }
            }}
            onClearComparison={() => {
              setBaselineSnapshot(null);
              setTrialSnapshot(null);
            }}
          />
        </div>
      </main>

      <footer className="se-footer">
        SolaraEcho v0.1 · Radio Atlas · Analytical terrestrial baselines only; no terrain,
        ionospheric skywave, or empirical coverage guarantees.
      </footer>
    </div>
  );
}
