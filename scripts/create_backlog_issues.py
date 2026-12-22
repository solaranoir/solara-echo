#!/usr/bin/env python3
"""Idempotent GitHub issue generator for SolaraEcho backlog JSON files.

Reads a ``schema_version: "1.0"`` backlog JSON file (such as
``SolaraEcho_Phases_3_5_Backlog.json``), ensures required phase/agent labels
exist, creates epic issues followed by story issues without duplicating
existing ``[SE-...]`` issues, and backfills cross-linked ``#<number>``
dependency references in issue bodies.

Usage:
    python3 scripts/create_backlog_issues.py --dry-run
    python3 scripts/create_backlog_issues.py --repo solaranoir/solara-echo
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

DEFAULT_REPO = "solaranoir/solara-echo"
DEFAULT_BACKLOG = (
    Path(__file__).resolve().parent.parent / "SolaraEcho_Phases_3_5_Backlog.json"
)

DEFAULT_LABEL_STYLES: dict[str, tuple[str, str]] = {
    "solaraecho": ("f9a825", "SolaraEcho propagation laboratory"),
    "epic": ("5319e7", "Epic tracking issue"),
    "story": ("1d76db", "Implementation story"),
    "phase-2": ("0e8a16", "Phase 2 completion (deferred terrain & applicability)"),
    "phase-3": ("006b75", "Phase 3: Real-world data pipeline"),
    "phase-4": ("fbca04", "Phase 4: Urban and indoor modeling"),
    "phase-5": ("b60205", "Phase 5: ML-assisted prediction"),
}


def gh_api(method: str, endpoint: str, payload: dict[str, Any] | None = None) -> Any:
    cmd = [
        "gh",
        "api",
        "-X",
        method,
        endpoint,
        "-H",
        "Accept: application/vnd.github+json",
    ]
    stdin_data = None
    if payload is not None:
        cmd.extend(["--input", "-"])
        stdin_data = json.dumps(payload)
    proc = subprocess.run(
        cmd, check=False, input=stdin_data, text=True, capture_output=True
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"gh api {method} {endpoint} failed ({proc.returncode}): "
            f"{proc.stderr.strip()} {proc.stdout.strip()}"
        )
    return json.loads(proc.stdout) if proc.stdout.strip() else None


def collect_required_labels(backlog: dict[str, Any]) -> dict[str, tuple[str, str]]:
    required: dict[str, tuple[str, str]] = {}
    for epic in backlog["epics"]:
        for lbl in ("solaraecho", epic_phase_label(epic), "epic"):
            required[lbl] = DEFAULT_LABEL_STYLES.get(lbl, ("ededed", ""))
        for story in epic["stories"]:
            for lbl in story["labels"]:
                required[lbl] = DEFAULT_LABEL_STYLES.get(lbl, ("ededed", ""))
            agent_lbl = f"agent:{story['suggested_agent']}"
            required[agent_lbl] = (
                "c5def5",
                f"Suggested agent: {story['suggested_agent']}",
            )
    return required


def ensure_labels(repo: str, backlog: dict[str, Any], dry_run: bool) -> None:
    required = collect_required_labels(backlog)
    if dry_run:
        for name in sorted(required):
            print(f"[dry-run label] {name}")
        return
    existing = {
        item["name"] for item in gh_api("GET", f"repos/{repo}/labels?per_page=100")
    }
    for name, (color, desc) in sorted(required.items()):
        if name in existing:
            continue
        gh_api(
            "POST",
            f"repos/{repo}/labels",
            {"name": name, "color": color, "description": desc},
        )
        print(f"[label created] {name}")


def get_existing_issues_by_id(repo: str) -> dict[str, int]:
    mapping: dict[str, int] = {}
    page = 1
    while True:
        items = gh_api("GET", f"repos/{repo}/issues?state=all&per_page=100&page={page}")
        if not items:
            break
        for item in items:
            if "pull_request" in item:
                continue
            match = re.match(r"^\[(SE-[A-Z0-9-]+)\]\s", item["title"])
            if match:
                mapping[match.group(1)] = int(item["number"])
        if len(items) < 100:
            break
        page += 1
    return mapping


def epic_phase_label(epic: dict[str, Any]) -> str:
    for story in epic["stories"]:
        for lbl in story["labels"]:
            if lbl.startswith("phase-"):
                return lbl
    return "solaraecho"


def render_epic_body(
    backlog: dict[str, Any],
    epic: dict[str, Any],
    id_to_num: dict[str, int],
) -> str:
    story_lines = [
        (
            f"- [ ] #{id_to_num[s['id']]} (`{s['id']}`) {s['title']}"
            if s["id"] in id_to_num
            else f"- `{s['id']}`: {s['title']}"
        )
        for s in epic["stories"]
    ]
    if epic["depends_on"]:
        dep_parts = [
            f"#{id_to_num[d]} (`{d}`)" if d in id_to_num else f"`{d}`"
            for d in epic["depends_on"]
        ]
        dep_line = f"{', '.join(dep_parts)} (summary gate only; story dependencies are authoritative)"
    else:
        dep_line = "None (builds on completed SolaraEcho v0.1)"

    assumptions_md = "\n".join(f"- {item}" for item in backlog["assumptions"])
    return (
        f"**Epic ID:** `{epic['id']}`\n"
        f"**Milestone:** {backlog['milestone']}\n"
        f"**Source roadmap stories:** {epic['source_roadmap_stories']}\n\n"
        f"## Stories\n"
        f"{chr(10).join(story_lines)}\n\n"
        f"## Epic dependencies\n"
        f"{dep_line}\n\n"
        f"## Phase assumptions\n"
        f"{assumptions_md}\n"
    )


def render_story_body(
    backlog: dict[str, Any],
    epic: dict[str, Any],
    story: dict[str, Any],
    id_to_num: dict[str, int],
) -> str:
    eid = epic["id"]
    epic_ref = (
        f"#{id_to_num[eid]} (`{eid}`) {epic['title']}"
        if eid in id_to_num
        else f"`{eid}` {epic['title']}"
    )
    tasks_md = "\n".join(f"- [ ] {task}" for task in story["tasks"])
    ac_md = "\n".join(
        f"- [ ] {criterion}" for criterion in story["acceptance_criteria"]
    )
    dod_md = "\n".join(
        f"- [ ] {item}" for item in backlog["coordination"]["definition_of_done"]
    )

    if story["depends_on"]:
        dep_parts = [
            f"#{id_to_num[d]} (`{d}`)" if d in id_to_num else f"`{d}`"
            for d in story["depends_on"]
        ]
        deps_md = ", ".join(dep_parts)
    else:
        deps_md = "None (builds on completed SolaraEcho v0.1)"

    return (
        f"**Story ID:** `{story['id']}`\n"
        f"**Epic:** {epic_ref}\n"
        f"**Suggested agent:** `{story['suggested_agent']}`\n\n"
        f"## Tasks\n"
        f"{tasks_md}\n\n"
        f"## Acceptance criteria\n"
        f"{ac_md}\n\n"
        f"## Depends on\n"
        f"{deps_md}\n\n"
        f"## Definition of done\n"
        f"{dod_md}\n\n"
        f"> Blocker policy: {backlog['coordination']['blocker_policy']}\n"
    )


def run(repo: str, backlog_path: Path, dry_run: bool, delay_s: float) -> int:
    backlog = json.loads(backlog_path.read_text(encoding="utf-8"))
    ensure_labels(repo, backlog, dry_run=dry_run)

    id_to_num: dict[str, int] = {} if dry_run else get_existing_issues_by_id(repo)
    next_fake_num = 1000

    # Pass 1: Create epics
    for epic in backlog["epics"]:
        eid = epic["id"]
        title = f"[{eid}] {epic['title']}"
        labels = list(dict.fromkeys(["solaraecho", epic_phase_label(epic), "epic"]))
        if eid in id_to_num:
            print(f"[epic exists] #{id_to_num[eid]} {title}")
            continue
        if dry_run:
            id_to_num[eid] = next_fake_num
            next_fake_num += 1
            print(f"[dry-run epic] {title} labels={labels}")
            continue
        body = render_epic_body(backlog, epic, id_to_num)
        created = gh_api(
            "POST",
            f"repos/{repo}/issues",
            {"title": title, "body": body, "labels": labels},
        )
        id_to_num[eid] = int(created["number"])
        print(f"[epic created] #{created['number']} {title} -> {created['html_url']}")
        time.sleep(delay_s)

    # Pass 2: Create stories
    for epic in backlog["epics"]:
        for story in epic["stories"]:
            sid = story["id"]
            title = f"[{sid}] {story['title']}"
            labels = list(
                dict.fromkeys([*story["labels"], f"agent:{story['suggested_agent']}"])
            )
            if sid in id_to_num:
                print(f"[story exists] #{id_to_num[sid]} {title}")
                continue
            if dry_run:
                id_to_num[sid] = next_fake_num
                next_fake_num += 1
                print(f"[dry-run story] {title} labels={labels}")
                continue
            body = render_story_body(backlog, epic, story, id_to_num)
            created = gh_api(
                "POST",
                f"repos/{repo}/issues",
                {"title": title, "body": body, "labels": labels},
            )
            id_to_num[sid] = int(created["number"])
            print(
                f"[story created] #{created['number']} {title} -> {created['html_url']}"
            )
            time.sleep(delay_s)

    # Pass 3: Backfill cross-linked issue numbers
    for epic in backlog["epics"]:
        eid = epic["id"]
        ebody = render_epic_body(backlog, epic, id_to_num)
        if dry_run:
            print(f"[dry-run link] {eid} (body {len(ebody)} chars)")
        else:
            gh_api("PATCH", f"repos/{repo}/issues/{id_to_num[eid]}", {"body": ebody})
            print(f"[epic linked] #{id_to_num[eid]} {eid}")
            time.sleep(delay_s / 2)
        for story in epic["stories"]:
            sid = story["id"]
            sbody = render_story_body(backlog, epic, story, id_to_num)
            if dry_run:
                print(f"[dry-run link] {sid} (body {len(sbody)} chars)")
            else:
                gh_api(
                    "PATCH", f"repos/{repo}/issues/{id_to_num[sid]}", {"body": sbody}
                )
                print(f"[story linked] #{id_to_num[sid]} {sid}")
                time.sleep(delay_s / 2)

    return 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create GitHub issues from a SolaraEcho backlog."
    )
    parser.add_argument("--repo", default=DEFAULT_REPO, help="Target owner/repo")
    parser.add_argument(
        "--backlog",
        type=Path,
        default=DEFAULT_BACKLOG,
        help="Path to backlog JSON file",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and preview labels, epics, stories and body rendering without API writes",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.35,
        help="Delay in seconds between GitHub API write calls",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    return run(
        repo=args.repo,
        backlog_path=args.backlog,
        dry_run=args.dry_run,
        delay_s=args.delay,
    )


if __name__ == "__main__":
    raise SystemExit(main())
