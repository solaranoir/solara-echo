# Interaction and state specification
- Draft inputs are distinct from submitted inputs and result. Any change marks result stale; hide or clearly label old metrics and disable capture/export until fresh.
- Explicit Calculate is default. Optional live mode debounces changes, cancels superseded requests and ignores out-of-order responses. No duplicate requests for identical submitted snapshots.
- Frequency dial: vertical drag as v4, keyboard arrows and exact MHz input; steps 5 kHz, 25 kHz, 1 MHz, 10 MHz. Proposed 30–3000 MHz UI bounds subject to backend applicability. Gain knobs use 0.5 dB increments; exact inputs remain available. Power slider covers 0.1–100 W in v4; exact entry and backend constraints take precedence.
- Map placement selects TX or RX explicitly; show role labels, keyboard-accessible coordinate editing and fit path. Geometric path is not LOS or coverage. Use existing basemap and attribution.
- Loading: disable duplicate submit, announce status. Error: preserve draft, explain field/model/API failure, allow retry. Reset: clear result and comparison snapshots after confirmation if needed.
- Mobile: stack workspace and controls, provide jump links, avoid horizontal scrolling at 320 CSS px. Focus visible; no color-only states. Test reduced motion and keyboard operation.
- Experimental distance explorer uses hypothetical distance only. Pattern lab does not change gain or predicted received power. Comparison snapshots must be immutable; delta B minus A, dB for received-power difference.
