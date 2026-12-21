# State ownership

Canonical typed scenario reducer owns scientific inputs and revision. Prediction state owns immutable submitted scenario, request ID, result and freshness. Workspace state owns panels, viewport, focus. Interaction state owns transient drag/drafts. Exploration state owns hypothetical distance and optional comparison. Undo/redo records committed scenarios only; new edit clears redo. No state duplication or rounded-value writeback.
