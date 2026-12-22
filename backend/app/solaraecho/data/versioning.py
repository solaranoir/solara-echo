"""Content-addressed immutable dataset versioning and verification (SE-P3-S03).

Implements the file-based snapshot layout specified in ADR-003:

    <output_dir>/<dataset_id>/<dataset_version>/
      observations.jsonl
      quarantine.jsonl
      manifest.json

where ``content_sha256`` is the SHA-256 hex digest of canonical sorted
``observations.jsonl`` bytes and ``dataset_version`` is deterministically
``f"{dataset_id}-{content_sha256[:12]}"``.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.solaraecho.data.ingestion import (
    FieldUnitSpec,
    IngestionDefaults,
    QuarantinedRecord,
    ingest_field_observations,
)
from app.solaraecho.data.quality import (
    FilteredOutRecord,
    QualityFilterConfig,
    apply_quality_filters,
)
from app.solaraecho.data.schemas import (
    DATASET_ID_PATTERN,
    CalibratedObservation,
    DatasetManifest,
)
from app.solaraecho.errors import SolaraEchoError


def canonical_observations_jsonl(observations: Sequence[CalibratedObservation]) -> bytes:
    """Serialize calibrated observations to canonical deterministic UTF-8 JSONL bytes."""

    ordered = sorted(observations, key=lambda item: (item.observed_at_utc, item.observation_id))
    if not ordered:
        return b""
    lines = [
        json.dumps(
            obs.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        )
        for obs in ordered
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def compute_observations_sha256(observations: Sequence[CalibratedObservation]) -> str:
    """Compute the canonical lowercase SHA-256 hex digest for ``observations``."""

    return hashlib.sha256(canonical_observations_jsonl(observations)).hexdigest()


def _canonical_quarantine_jsonl(
    quarantined: Sequence[QuarantinedRecord],
    filtered: Sequence[FilteredOutRecord],
) -> bytes:
    entries: list[dict[str, Any]] = []
    for q in quarantined:
        entries.append(
            {
                "stage": "ingestion",
                "code": q.rejection_code,
                "observation_id": q.observation_id,
                "source_file": q.source_file,
                "record_index": q.record_index,
                "reason": q.reason,
                "raw_record": q.raw_record,
            }
        )
    for f in filtered:
        entries.append(
            {
                "stage": "quality_filter",
                "code": f.filter_code,
                "observation_id": f.observation_id,
                "observed_at_utc": f.observed_at_utc.isoformat(),
                "reason": f.reason,
            }
        )
    entries.sort(
        key=lambda item: (
            str(item["stage"]),
            str(item["code"]),
            str(item.get("observation_id") or ""),
            str(item.get("source_file") or ""),
            int(item.get("record_index", -1)),
        )
    )
    if not entries:
        return b""
    lines = [
        json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        for entry in entries
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _canonical_manifest_json(manifest: DatasetManifest) -> bytes:
    text = json.dumps(manifest.model_dump(mode="json"), sort_keys=True, indent=2, ensure_ascii=True)
    return (text + "\n").encode("utf-8")


def build_dataset_snapshot(
    *,
    dataset_id: str,
    input_paths: Sequence[Path],
    output_dir: Path,
    filter_config: QualityFilterConfig | None = None,
    defaults: IngestionDefaults | None = None,
    unit_spec: FieldUnitSpec | None = None,
    allow_existing_identical: bool = True,
) -> tuple[DatasetManifest, Path]:
    """Ingest, quality-filter, and persist an immutable content-addressed dataset snapshot."""

    normalized_id = dataset_id.strip()
    if not DATASET_ID_PATTERN.match(normalized_id):
        raise SolaraEchoError(
            f"Invalid dataset_id '{dataset_id}'",
            code="invalid_dataset_id",
            details={"dataset_id": dataset_id},
        )
    if not input_paths:
        raise SolaraEchoError(
            "build_dataset_snapshot requires at least one input path",
            code="empty_input_paths",
        )

    sorted_paths = sorted(input_paths, key=lambda p: (p.name, str(p)))
    all_observations: list[CalibratedObservation] = []
    all_quarantined: list[QuarantinedRecord] = []
    combined_rejections: Counter[str] = Counter()
    source_names: list[str] = []

    for path in sorted_paths:
        res = ingest_field_observations(path, defaults=defaults, unit_spec=unit_spec)
        source_names.extend(res.source_files)
        all_observations.extend(res.observations)
        all_quarantined.extend(res.quarantined)
        combined_rejections.update(res.rejection_counts_by_code)

    filter_result = apply_quality_filters(all_observations, config=filter_config)
    combined_rejections.update(filter_result.dropped_counts_by_code)

    obs_bytes = canonical_observations_jsonl(filter_result.retained)
    quarantine_bytes = _canonical_quarantine_jsonl(all_quarantined, filter_result.dropped)
    content_sha256 = hashlib.sha256(obs_bytes).hexdigest()
    dataset_version = f"{normalized_id}-{content_sha256[:12]}"

    retained = filter_result.retained
    freq_range: tuple[float, float] | None = None
    if retained:
        freqs = [obs.frequency_mhz for obs in retained]
        freq_range = (min(freqs), max(freqs))

    manifest = DatasetManifest(
        dataset_id=normalized_id,
        dataset_version=dataset_version,
        content_sha256=content_sha256,
        created_from_sources=tuple(sorted(source_names)),
        total_input_records=len(all_observations) + len(all_quarantined),
        retained_records=len(retained),
        quarantined_ingestion_records=len(all_quarantined),
        filtered_quality_records=len(filter_result.dropped),
        rejection_counts_by_code=dict(sorted(combined_rejections.items())),
        filter_config=filter_result.filter_config.model_dump(mode="json"),
        campaigns=tuple(sorted({obs.provenance.campaign_id for obs in retained})),
        licenses=tuple(sorted({obs.provenance.license for obs in retained})),
        geographic_groups=tuple(sorted({obs.provenance.geographic_group for obs in retained})),
        environments=tuple(sorted({obs.environment for obs in retained})),
        frequency_range_mhz=freq_range,
    )
    manifest_bytes = _canonical_manifest_json(manifest)

    snapshot_dir = output_dir / normalized_id / dataset_version
    obs_path = snapshot_dir / "observations.jsonl"
    quarantine_path = snapshot_dir / "quarantine.jsonl"
    manifest_path = snapshot_dir / "manifest.json"

    if snapshot_dir.exists():
        if (
            allow_existing_identical
            and obs_path.exists()
            and manifest_path.exists()
            and obs_path.read_bytes() == obs_bytes
            and manifest_path.read_bytes() == manifest_bytes
        ):
            return manifest, snapshot_dir
        raise SolaraEchoError(
            f"Immutable dataset snapshot directory already exists with conflicting content: "
            f"{snapshot_dir}",
            code="immutable_dataset_conflict",
            details={"snapshot_dir": str(snapshot_dir)},
        )

    snapshot_dir.mkdir(parents=True, exist_ok=False)
    obs_path.write_bytes(obs_bytes)
    quarantine_path.write_bytes(quarantine_bytes)
    manifest_path.write_bytes(manifest_bytes)
    return manifest, snapshot_dir


def load_dataset_snapshot(
    snapshot_dir: Path,
) -> tuple[DatasetManifest, tuple[CalibratedObservation, ...]]:
    """Verify integrity of an immutable snapshot and return ``(manifest, observations)``."""

    manifest_path = snapshot_dir / "manifest.json"
    obs_path = snapshot_dir / "observations.jsonl"
    if not manifest_path.is_file() or not obs_path.is_file():
        raise SolaraEchoError(
            f"Snapshot directory {snapshot_dir} is missing manifest.json or observations.jsonl",
            code="dataset_integrity_error",
            details={"snapshot_dir": str(snapshot_dir)},
        )

    try:
        manifest = DatasetManifest.model_validate(
            json.loads(manifest_path.read_text(encoding="utf-8"))
        )
    except (json.JSONDecodeError, ValidationError) as exc:
        raise SolaraEchoError(
            f"Invalid manifest.json in {snapshot_dir}: {exc}",
            code="dataset_integrity_error",
            details={"snapshot_dir": str(snapshot_dir)},
        ) from exc

    raw_bytes = obs_path.read_bytes()
    actual_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    if actual_sha256 != manifest.content_sha256:
        raise SolaraEchoError(
            f"SHA-256 integrity mismatch in {snapshot_dir}: expected {manifest.content_sha256}, "
            f"computed {actual_sha256}",
            code="dataset_integrity_error",
            details={
                "expected_sha256": manifest.content_sha256,
                "actual_sha256": actual_sha256,
            },
        )

    observations: list[CalibratedObservation] = []
    text = raw_bytes.decode("utf-8")
    for line_num, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            observations.append(CalibratedObservation.model_validate(json.loads(line)))
        except (json.JSONDecodeError, ValidationError) as exc:
            raise SolaraEchoError(
                f"Corrupted observation on line {line_num} of {obs_path}: {exc}",
                code="dataset_integrity_error",
                details={"line": line_num},
            ) from exc

    if len(observations) != manifest.retained_records:
        raise SolaraEchoError(
            f"Row count mismatch in {snapshot_dir}: manifest declares "
            f"{manifest.retained_records}, found {len(observations)}",
            code="dataset_integrity_error",
            details={
                "manifest_retained_records": manifest.retained_records,
                "actual_records": len(observations),
            },
        )

    canonical_sha = compute_observations_sha256(observations)
    if canonical_sha != manifest.content_sha256:
        raise SolaraEchoError(
            f"Non-canonical observations.jsonl ordering or encoding in {snapshot_dir}",
            code="dataset_integrity_error",
            details={
                "manifest_sha256": manifest.content_sha256,
                "canonical_sha256": canonical_sha,
            },
        )

    return manifest, tuple(observations)


def verify_dataset_snapshot(snapshot_dir: Path) -> DatasetManifest:
    """Verify snapshot schema, row counts, and SHA-256 integrity, returning its manifest."""

    manifest, _ = load_dataset_snapshot(snapshot_dir)
    return manifest
