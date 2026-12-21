# Scope and integration decisions
V4 is a preferred visual reference, not an approved production scope. Original backlog S14–S16 remains authoritative. Proposed enhancements (rotary controls, live mode, distance explorer, observatory mode, comparison) require owner prioritization. Antenna patterns are future experimental work; no coupling to physics. No terrain, coverage, HF skywave, ray tracing or ML.

Audit route, shared theme, map library, request client, OpenAPI and test conventions. Do not invent endpoint paths or response keys; fixtures are view-model examples only. Use canonical backend units, model registry and validation. Prototype uses spherical haversine; production uses backend WGS84. The prototype has no actual map tiles. Preserve attribution and do not ship decorative schematic contours as real geography.

Design freeze decisions: desktop layout, mobile order, token reconciliation, exact input bounds, optional feature scope, chart library, API adapter, stale result treatment, live debounce policy, export schema, accessibility evidence. Owner approval required.
