# Component contracts

Controlled inputs, typed props, explicit unit semantics, no duplicated scientific state. Every interactive control needs accessible name, keyboard/touch alternative, disabled/invalid states and tests.

| Component | Layer | Inputs | Behavior | Scope |
|---|---|---|---|---|
| RotaryDial | primitive | value, bounds, step, unit | commit, keyboard, pointer, exact input | P0 |
| DigitalReadout | primitive | value, unit, freshness | accessible formatted value | P0 |
| PrecisionInput | primitive | canonical value, constraints | draft, validate, commit | P0 |
| LogarithmicSlider | primitive | positive watts, bounds | commit, keyboard, exact input | P0 |
| FrequencyTuner | composition | frequency_hz, steps | commit, preset | P0 |
| PowerInstrument | composition | watts | commit; W/dBm | P0 |
| GainDial | composition | role, gain_dbi | commit | P0 |
| StationEditor | composition | role, coordinates, gain, loss | commit, place | P0 |
| ModelSelector | composition | registry, model, parameters | select, commit | P0 |
| EchoMap | composition | stations, path, placement mode | place, drag, fit | P0 |
| PredictionSummary | composition | result, freshness | four measurements | P0 |
| SignalJourney | composition | link budget | six stages and table | P0 |
| DistanceExplorer | composition | model, hypothetical distance | independent preview | P0 |
| ModelDetails | composition | metadata, warnings | show assumptions | P0 |
| EchoWorkspace | workspace | scenario, workspace state | orchestrate | P0 |
| AnalyticalDeck | workspace | result, deck state | collapse, summary, expand | P0 |
| ObservatoryMode | workspace | focus state | enter, exit, restore focus | P0 |
| FieldGuide | workspace | static content | navigate | P0 |
| ComparisonLab | workspace | immutable snapshots | capture, compare, export | P1 |
| PatternLab | workspace | illustrative pattern | orientation, probe | v0.2 |
