# Solara Instruments Workshop v0.2 — SI-02
Cumulative replacement for the v0.1 starter, not a patch. Extract into a clean frontend directory or review the diff before merging. Run `npm install`, `npm test`, `npm run build`, `npm run dev`.

Includes SI-01 RF instruments plus controlled StationEditor, CoordinateEditor, StationMarker, StationSchematic and pure station-domain helpers. Canonical coordinates are WGS84 decimal degrees; gains dBi; attenuation nonnegative dB. Coordinates commit atomically, exact values are retained, and swap exchanges locations only. The global schematic is not a basemap or geodesic path; nearby markers overlap. Production map dragging, fit-path, reducer undo, request integration and persistence are deferred to workspace integration. Feedline slider currently commits each change; gesture coalescing belongs to the scenario reducer. The 0–100 dB loss range is a proposed UI bound, not a backend contract. No predictions or external services.

## Agent acceptance
- DF-019/020/022/027/043/046: controlled gain and coordinate controls; explicit placement mode; keyboard coordinate alternative; canonical values; invalid inputs never commit.
- Verify cancellation, boundary values, antimeridian/poles, swap preservation, pointer/touch placement, screen reader labels and responsive layout.
- Add component tests for reset, placement cancellation, feedline changes and parent synchronization; real map adapter must implement drag and fit-path later.
- Existing SI-01 source retained; full dependency installation, build, Vitest and browser verification required before acceptance.
