# Acceptance and traceability
| ID | Story | Scenario | Expected |
|---|---|---|---|
| UI-01 | S14 | Enter coordinates and valid FSPL inputs | Submit normalized scenario |
| UI-02 | S14 | Empty/negative frequency, zero distance, unsupported model | Clear error, no successful result |
| UI-03 | S14 | Select log-distance | Required parameters visible and validated |
| UI-04 | S15 | Render analytical fixture | Two-decimal metrics, correct units and metadata |
| UI-05 | S15 | Edit draft after success | Stale result, capture/export unavailable |
| UI-06 | S15 | Map path | TX/RX labels and geometric-only disclaimer |
| UI-07 | S16 | Network failure then retry | Draft preserved, successful retry |
| UI-08 | S16 | Keyboard and touch controls | Exact-entry fallback, visible focus |
| UI-09 | S16 | 320, 768, 1440 px viewport | No clipped essential controls |
| UI-10 | S16 | Complete API workflow | Matches independent fixture within agreed tolerance |
| UI-11 | optional | Rapid live edits | Latest response wins |
| UI-12 | optional | Capture A, edit, capture B | A unchanged, correct delta |
| UI-13 | experimental | Rotate pattern | Relative response changes, prediction unchanged |

Run existing lint/typecheck/unit/integration/E2E commands after audit. Capture screenshots and accessibility results. No browser execution has been performed for this kit. These are test specifications, not passing test evidence.
