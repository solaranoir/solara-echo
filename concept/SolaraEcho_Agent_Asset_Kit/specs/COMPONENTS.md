# Component contracts (proposed)
| Component | Inputs | Events / behavior | Scope |
|---|---|---|---|
| EchoWorkspace | scenario, registry, request state | owns draft and submitted snapshot | P0 |
| EchoMap | coordinates, selected role, submitted path | select station, fit path; manual fallback | P0 |
| StationEditor | role, coordinates, gain, loss | edit exact values | P0 |
| FrequencyTuner | MHz, step, bounds | drag/keyboard/number entry; band presets | P0 exact input; dial proposed |
| PowerInstrument | watts | logarithmic slider + exact input | P0 exact input; slider proposed |
| GainDial | dBi, role | half-dB steps, exact input | P0 exact input; dial proposed |
| ModelSelector | registry capabilities | select ID, show required parameters | P0 |
| PredictionSummary | submitted result | show units and stale status | P0 |
| SignalJourney | submitted link budget | show cumulative dBm and contribution dB | P0 breakdown; enhanced chart proposed |
| ModelDetails | version, assumptions, applicability | display authoritative metadata | P0 |
| DistanceExplorer | result, hypothetical distance | separate local exploration, never mutate stations | P1 proposed |
| ObservatoryMode | expanded flag | expand map; restore controls and focus | P1 proposed |
| ComparisonLab | immutable A/B snapshots | capture, compare, export | P1 proposed |
| PatternLab | shape, orientation, probe | illustrative relative response only | future experimental |

SVGs are static primitives; production controls need semantic HTML, event handling, accessible values and responsive layout. Do not use SVG as the only accessible control. Reuse existing chart/map libraries where possible.
