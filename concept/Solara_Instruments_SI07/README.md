# Solara Instruments Workshop v0.2 — SI-02
Cumulative replacement for the v0.1 starter, not a patch. Extract into a clean frontend directory or review the diff before merging. Run `npm install`, `npm test`, `npm run build`, `npm run dev`.

Includes SI-01 RF instruments plus controlled StationEditor, CoordinateEditor, StationMarker, StationSchematic and pure station-domain helpers. Canonical coordinates are WGS84 decimal degrees; gains dBi; attenuation nonnegative dB. Coordinates commit atomically, exact values are retained, and swap exchanges locations only. The global schematic is not a basemap or geodesic path; nearby markers overlap. Production map dragging, fit-path, reducer undo, request integration and persistence are deferred to workspace integration. Feedline slider currently commits each change; gesture coalescing belongs to the scenario reducer. The 0–100 dB loss range is a proposed UI bound, not a backend contract. No predictions or external services.

## Agent acceptance
- DF-019/020/022/027/043/046: controlled gain and coordinate controls; explicit placement mode; keyboard coordinate alternative; canonical values; invalid inputs never commit.
- Verify cancellation, boundary values, antimeridian/poles, swap preservation, pointer/touch placement, screen reader labels and responsive layout.
- Add component tests for reset, placement cancellation, feedline changes and parent synchronization; real map adapter must implement drag and fit-path later.
- Existing SI-01 source retained; full dependency installation, build, Vitest and browser verification required before acceptance.

## SI-03: Scientific telemetry (v0.3)
Cumulative SI-01–03 workshop. New telemetry deck, four scientific readouts, freshness status, typed reducer, fixed fixture and failure/reordering demonstrations. The sample is independent of the RF controls; no real API or live propagation calculation is wired. Scenario edit is simulated. Request IDs must be unique within the session. Production runtime decoding, cancellation, timeout/retry and integration with canonical scenario state remain future work. DF-030, DF-024, DF-044, DF-048, DF-046. Run npm install, npm test, npm run build and npm run dev. Review keyboard/screen-reader behavior manually.

## SI-04 Signal Journey (v0.4)
Six cumulative stages with signed contributions, adaptive SVG axis, accessible table and independent hypothetical controls. Backend mode requires a matching authoritative received-power value; the 1e-6 dB consistency tolerance is a proposed numerical default, not an empirical accuracy claim. The eventual API adapter must bind the budget and prediction to the same scenario revision and validate the full response. Negative gain is valid; signed modeled path loss is preserved. Gallery bounds are illustrative. No production API integration yet.

New files: `src/journey-domain.ts`, `src/journey.tsx`, `src/journey.css`, `src/journey-domain.test.ts`. Run `npm install`, `npm test`, `npm run build`, `npm run dev`. Full React build and browser accessibility testing remain pending.

## SI-05 Analytical Explorer (v0.5)
Controlled PathLossExplorer and independent ExplorerWorkshop. Logarithmic distance 100 m–100 km, FSPL and log-distance comparison, explicit reference distance/loss and exponent, adaptive chart, selected-value table. Reference loss is held fixed on frequency changes unless explicitly reset. These are demonstration bounds, not backend model limits. No station or prediction mutation. Local preview only. Production integration must validate model versions and applicable domains against backend contracts and shared fixtures. Full React build/browser tests pending.

## SI-06 Model Intelligence (v0.6)

Adds registry-driven model cards, controlled selection, explicit parameter commits, model equations, assumptions, limitations and hypothetical-distance applicability checks. Registry is a typed local fixture, not a runtime-validated backend response. Parameter bounds and defaults are illustrative; reconcile with OpenAPI before production. The model workshop is independent of other gallery controls. Illustrations reused from the design freeze assets. No terrain or confidence modeling. Tests in `src/model-domain.test.ts` require installed dependencies. Full React build and accessibility checks remain pending.

## SI-07 / Observatory workspace

Default view integrates the instruments through a canonical scenario reducer, manual and 400 ms debounced local preview, 20-entry undo history, coordinate swapping, focus and analytical deck modes, and independent distance exploration. The isolated workshop remains accessible. Preview uses spherical geometry, not ellipsoidal WGS84, and is explicitly not authoritative. No backend, real map, persistence, Field Guide, exports, or full mobile drawer implementation yet. History records each committed update, including slider updates; drag transaction coalescing remains pending. Responsive panel switching is an interim implementation. Full React build and browser tests remain pending. Domain compilation and six standalone assertions passed. Run npm install, npm test, npm run build locally.
