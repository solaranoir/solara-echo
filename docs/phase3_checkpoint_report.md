# SolaraEcho — End Phase 3 Baseline Evaluation & Decision Checkpoint Report

**Epic:** `SE-P3-E03` (#35) Phase 3: Geographically held-out evaluation and baseline report  
**Stories Completed:** `SE-P3-S06` (#50), `SE-P3-S07` (#51)  
**Phase 3 Epics Completed:** `SE-P3-E01` (#33, PR #68), `SE-P3-E02` (#34, PR #69), `SE-P3-E03` (#35)  
**Roadmap Checkpoint (p. 3):** *"End Phase 3: Are measurements sufficiently calibrated and geographically diverse for ML? If not, prioritize collection."*  
**Date:** 2026-12-22  
**Pipeline Status:** **VERIFIED** (calibrated ingestion, quality filtering, SHA-256 versioning, geospatial context, zero-leakage feature tables, and spatial-holdout evaluation harness complete)  
**ML Data Readiness Decision:** **`collect_more_field_data`** — owner approval required for next phase transition.

---

## 1. Reproducible Reference Baseline Benchmark

Generated from the bundled calibrated-schema reference campaign fixture
(`backend/app/solaraecho/evaluation/phase3_reference_campaign.json`, explicitly tagged
`source_system = "phase3_reference_fixture"` — **not** real field measurements):

- **Dataset Version:** `phase3_reference_campaign-fdddf7cc0469`
- **Dataset Content SHA-256:** `fdddf7cc0469694c4112ea3d31972262f18be1acaab580608de47e786bb74eb0`
- **Feature Pipeline Version:** `0.1.0` (`leakage_free_per_row = true`)
- **Spatial Holdout Groups:** `us_ca_bay_urban`, `us_wa_puget_suburban` (`buffer_distance_m = 10000 m`, `zero_group_leakage_verified = true`)
- **Real Field Data Verified:** `False`
- **Empirical Accuracy Claimed:** `False`

### 1.1 Physics Baseline Comparison (Geographic Holdout, N = 8)

| Spec ID | Model | Version | Holdout N | MAE (dB) | RMSE (dB) | Signed Bias (dB) | Terrain Checked |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| `fspl_baseline` | `fspl` | `0.1.0` | 8 | 13.45 | 14.04 | -13.45 | `none` |
| `fspl_terrain_checked` | `fspl` | `0.1.0` | 8 | 13.45 | 14.04 | -13.45 | `fixture_flat_earth` |
| `log_distance_n2_5` | `log_distance` | `0.1.0` | 8 | 11.44 | 14.30 | -9.37 | `none` |
| `log_distance_n3_0` | `log_distance` | `0.1.0` | 8 | 10.29 | 11.15 | -1.57 | `none` |

### 1.2 Provisional Environment-Specific Target Methodology

Per the Roadmap (p. 3), universal numerical accuracy thresholds are **not** imposed before
calibrated field data exists. Targets are proposed per environment as
`max(2 × mean_calibration_uncertainty_db, 0.75 × best_physics_baseline_mae_db)` rounded to
`0.5 dB`:

| Environment | Holdout N | Best Baseline | Baseline MAE (dB) | Mean Cal Unc (dB) | Proposed Target MAE (dB) | Status |
| --- | ---: | --- | ---: | ---: | ---: | --- |
| `suburban` | 4 | `log_distance_n2_5` | 9.96 | 0.90 | 7.5 | `provisional_reference_fixture` |
| `urban` | 4 | `log_distance_n3_0` | 10.52 | 1.05 | 8.0 | `provisional_reference_fixture` |

---

## 2. End Phase 3 Decision Checkpoint Audit

| Criterion | Observed (Reference Fixture) | Target Threshold | Status |
| --- | ---: | ---: | --- |
| Calibrated ingestion, quality filtering, SHA-256 versioning, & spatial holdouts | Verified | Passing CI | PASS |
| Geographic group diversity (`geographic_group`) | 4 | >= 4 | PASS |
| Environment diversity | 3 (`open_rural`, `suburban`, `urban`) | >= 2 | PASS |
| Frequency-band diversity | 2 (`VHF`, `UHF`) | >= 2 | PASS |
| Calibrated receiver device diversity | 2 (`rx-sdr-01`, `rx-sdr-02`) | >= 2 | PASS |
| Calibration uncertainty documented | 100.0% | >= 90% | PASS |
| Geographically held-out sample count | 8 | >= 20 | GAP |
| Real calibrated field campaign provenance (non-fixture) | `False` (`phase3_reference_fixture`) | `True` | GAP |

### Recommendation for Owner Decision

1. **Do NOT train or ship Phase 5 ML models yet** (`decision = "collect_more_field_data"`):
   ingest real, calibrated, geographically diverse field measurement campaigns via
   `python -m app.solaraecho.data.cli build` and re-run the benchmark CLI below to replace
   provisional reference figures with empirical field evidence.
2. **Phase 4 Physics & ITU-R Modeling (`SE-P4-E01` #36) may proceed in parallel** pending
   owner approval: ITU-R P.1812 (terrestrial path-specific terrain/clutter) and ITU-R P.1238
   (indoor + material/obstruction losses) are physics-based models verified against official
   ITU-R reference fixtures and do not require ML training data.

---

## 3. Single-Command Reproduction

```bash
# Reproduce this reference baseline benchmark end-to-end:
cd backend && python -m app.solaraecho.evaluation.cli reference-demo \
  --work-dir /tmp/solaraecho-phase3-demo \
  --output-json /tmp/solaraecho-phase3-demo/baseline_report.json \
  --output-md /tmp/solaraecho-phase3-demo/baseline_report.md

# Run the exact same benchmark against a real calibrated field snapshot:
cd backend && python -m app.solaraecho.evaluation.cli benchmark \
  --dataset-dir path/to/datasets/<dataset_id>/<dataset_version> \
  --feature-dir path/to/features/<dataset_id>/<feature_table_version> \
  --holdout-group <region_a> --holdout-group <region_b> \
  --buffer-m 10000 \
  --output-json baseline_report.json \
  --output-md baseline_report.md
```
