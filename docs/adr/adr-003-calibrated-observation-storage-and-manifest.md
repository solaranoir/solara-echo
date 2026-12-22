# ADR-003: Calibrated Observation Storage Layout, Provenance Separation, and Immutable Dataset Manifests

- **Status:** Accepted
- **Date:** 2026-12-22
- **Story:** `SE-P3-S01` (#45), Epic `SE-P3-E01` (#33)
- **Extends:** [ADR-001](adr-001-radio-atlas-integration-audit.md), [ADR-002](adr-002-terrain-contracts-and-schema-evolution.md)

---

## 1. Context

Phase 3 (`SE-P3-E01` – `SE-P3-E03`) introduces real-world RF field measurements so
SolaraEcho can benchmark propagation models on geographically held-out empirical datasets.
Per [ADR-001](adr-001-radio-atlas-integration-audit.md) and `SolaraEcho_MVP_Brief.md` §7:

- Radio Atlas's live PostgreSQL database and ingestion worker (`app/ingestion/worker`) track
  real-time spot detections (WSPR, PSKReporter, RBN, SolaraSignal) and hourly rollups.
- Spot detection events are **not** calibrated path-loss observations (they typically lack
  calibrated TX power, antenna gains, feedline losses, and absolute receiver calibration).
- SolaraEcho's online prediction API (`/api/v1/solaraecho/*`) must remain stateless with
  zero database coupling, while offline Phase 3 data pipelines must produce auditable,
  reproducible, content-addressed dataset snapshots.

---

## 2. Decisions

### 2.1 Strict Type-Level Separation of Calibrated Measurements vs. Detection Events

1. **`CalibratedObservation`** (`backend/app/solaraecho/data/schemas.py`) is the sole
   contract eligible for empirical path-loss evaluation and downstream ML training. It
   enforces at schema validation time:
   - `provenance.observation_kind == "calibrated_field_measurement"`
   - `provenance.calibration_status == "calibrated"`
   - `receiver_device.calibration_status == "calibrated"`
   - Explicit TX/RX coordinates (non-coincident WGS84), antenna heights AGL (`m`), antenna
     gains (`dBi`), feedline/system losses (`dB`), frequency (`MHz > 0`), TX power (`dBm`),
     timezone-aware UTC timestamp, environment tag, geographic holdout group, and license.
   - Exact link-budget consistency:
     ```text
     observed_path_loss_db = tx_power_dbm + tx_gain_dbi + rx_gain_dbi
                             - tx_feedline_loss_db - rx_feedline_loss_db
                             - additional_losses_db - received_power_dbm
     ```
   - When `measurement_input_kind == "rssi_with_offset"`, `received_power_dbm` MUST equal
     `raw_rssi_dbm + receiver_device.calibration_offset_db`.
2. **`UncalibratedDetectionEvent`** is a distinct schema with
   `observation_kind == "detection_summary"` and
   `eligible_for_empirical_path_loss: Literal[False] = False`. Future SolaraSignal
   validated summaries may enter the calibrated pipeline only through an explicit intake
   gate (`SolaraSignalSummaryIntake`) that verifies full calibration preconditions and
   quarantines any uncalibrated or SNR-only spot report.

### 2.2 File-Based Immutable Dataset Storage Layout (Zero DB Coupling)

Curated observation snapshots are stored as immutable, content-addressed directories rather
than adding Alembic migrations or tables to Radio Atlas's live operational database:

```text
<datasets_root>/
  <dataset_id>/
    <dataset_version>/                 # e.g. portland_vhf-9f2c8a1b4e01
      observations.jsonl               # Canonical sorted CalibratedObservation JSON Lines
      quarantine.jsonl                 # Auditable ingestion quarantines + quality-filter drops
      manifest.json                    # DatasetManifest with SHA-256, counts, provenance, filters
```

- **Canonical ordering:** `observations.jsonl` is sorted deterministically by
  `(observed_at_utc, observation_id)` with sorted JSON keys, compact separators `("," , ":")`,
  and ASCII-safe UTF-8 encoding.
- **Content addressing:** `content_sha256` is the lowercase hex SHA-256 digest of
  `observations.jsonl`. `dataset_version` is derived deterministically as
  `<dataset_id>-<content_sha256[:12]>`. No wall-clock build timestamp is embedded in hashed
  artifacts, guaranteeing byte-identical outputs across repeated runs on identical inputs.
- **Immutability & integrity verification:** Snapshot builders refuse to overwrite an
  existing version directory with conflicting content; `verify_dataset_snapshot()` re-parses
  every record and verifies both row counts and `content_sha256` before any evaluation or
  training job consumes a snapshot.

### 2.3 Manifest Schema (`DatasetManifest`)

Every `manifest.json` records:
- `schema_version` (`"0.1"`), `dataset_id`, `dataset_version`, `dataset_kind = "calibrated_field"`
- `content_sha256` (64-char hex digest)
- `created_from_sources` (sorted source file identifiers)
- Exact accounting invariant:
  `total_input_records == retained_records + quarantined_ingestion_records + filtered_quality_records`
- `rejection_counts_by_code` and serialized `filter_config`
- Provenance summaries: sorted `campaigns`, `licenses`, `geographic_groups`, `environments`,
  and `frequency_range_mhz`
- `empirical_accuracy_claimed = False` (datasets alone are evaluation inputs, not accuracy claims)

---

## 3. Consequences

- **Positive:** Complete isolation from Radio Atlas's live PostgreSQL / ingestion worker
  (zero migration or operational blast radius); guaranteed byte-for-byte reproducibility in
  offline CI and field benchmarks; impossible for uncalibrated spots to leak silently into
  empirical benchmarks or Phase 5 ML training.
- **Trade-off:** Large multi-gigabyte campaigns in future phases may optionally mirror
  `observations.jsonl` to Parquet (`pyarrow` optional extra) alongside the canonical
  manifest while keeping the same `DatasetManifest` contract and SHA-256 verification model.
