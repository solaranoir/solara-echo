# Agent handoff
1. Audit existing frontend, API schemas, routing, map, design tokens and test tooling; report conflicts before changes.
2. Use the original MVP backlog as scope authority. V4 is visual/interaction guidance only. Do not treat experimental controls as approved scientific models.
3. Submit a design-freeze proposal including component ownership, mobile layout, API mapping and P1 feature choices. Obtain owner approval before implementation.
4. Implement S14, S15, S16 in dependency order. Reuse existing components and avoid unrelated refactors. Do not duplicate existing issues.
5. Backend is authoritative for scientific results. Prototype JavaScript is not production physics. Use WGS84 geodesy from backend; never present schematic map as real terrain.
6. Use exact-entry alternatives for all knobs. Keyboard, touch, screen-reader and reduced-motion support are required. Keep labels and units visible; do not rely on color.
7. Return PR, story IDs, test evidence, screenshots at desktop/mobile, unresolved risks and deviations. Do not claim browser tests or empirical accuracy without evidence.
