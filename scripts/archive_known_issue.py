#!/usr/bin/env python3
"""Create and validate Git-backed Harrier known issue records."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
ISSUES_DIR = REPO_ROOT / "knowledgebase" / "issues"
INDEX_PATH = ISSUES_DIR / "index.json"
TEMPLATE_PATH = REPO_ROOT / "knowledgebase" / "templates" / "known-issue.md"
VALID_STATUSES = {"draft", "validated", "promoted", "deprecated"}


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "known-issue"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_index(path: Path = INDEX_PATH) -> dict[str, Any]:
    if not path.exists():
        return {"schema_version": 1, "updated_at": None, "issues": []}
    return json.loads(path.read_text())


def next_kb_id(index: dict[str, Any]) -> str:
    highest = 0
    for issue in index.get("issues", []):
        match = re.fullmatch(r"KB-(\d{4})", issue.get("id", ""))
        if match:
            highest = max(highest, int(match.group(1)))
    return f"KB-{highest + 1:04d}"


def load_source_report(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    data = json.loads(path.read_text())
    root_cause = data.get("root_cause") or {}
    recommendations = data.get("recommendations") or []
    return {
        "scenario": data.get("scenario"),
        "investigation_id": data.get("investigation_id"),
        "category": root_cause.get("category"),
        "confidence": root_cause.get("confidence"),
        "summary": root_cause.get("summary"),
        "recommendations": [
            rec.get("title")
            for rec in recommendations
            if isinstance(rec, dict) and rec.get("title")
        ],
    }


def source_report_label(value: str | None) -> str | None:
    if not value:
        return None
    path = Path(value).expanduser()
    try:
        resolved = path.resolve()
        if resolved.is_relative_to(REPO_ROOT):
            return str(resolved.relative_to(REPO_ROOT))
    except OSError:
        pass
    return value


def _markdown_list(values: list[str], fallback: str) -> str:
    if not values:
        return fallback
    return "\n".join(f"- {value}" for value in values)


def _inline_code_list(values: list[str]) -> str:
    if not values:
        return "None"
    return ", ".join(f"`{value}`" for value in values)


def render_markdown(
    *,
    kb_id: str,
    title: str,
    status: str,
    category: str,
    severity: str,
    confidence: str,
    created_at: str,
    owner: str,
    scenarios: list[str],
    source_reports: list[str],
    tags: list[str],
    symptom: str,
    signals: list[str],
    root_cause: str,
    fix: str,
) -> str:
    template = TEMPLATE_PATH.read_text()
    return template.format(
        kb_id=kb_id,
        title=title,
        status=status,
        category=category,
        severity=severity,
        confidence=confidence,
        created_at=created_at,
        updated_at=created_at,
        owner=owner or "Unassigned",
        scenarios=_inline_code_list(scenarios),
        source_reports=_inline_code_list(source_reports),
        tags=_inline_code_list(tags),
        symptom=symptom or "Describe the operator-visible symptom.",
        signals=_markdown_list(signals, "- Add stable log, metric, DB, IAM, or deploy-mode signals."),
        root_cause=root_cause or "Describe the confirmed or suspected root cause.",
        fix=fix or "Describe the safest fix path and any PR-ready changes.",
        validation="- Add validation commands, report paths, and expected categories.",
        rollback="- Add rollback steps or explain why rollback is not applicable.",
    )


def build_entry(
    *,
    kb_id: str,
    title: str,
    status: str,
    category: str,
    severity: str,
    confidence: str,
    file_path: Path,
    scenarios: list[str],
    source_reports: list[str],
    signals: list[str],
    tags: list[str],
) -> dict[str, Any]:
    return {
        "id": kb_id,
        "title": title,
        "status": status,
        "category": category,
        "severity": severity,
        "confidence": confidence,
        "file": str(file_path.relative_to(REPO_ROOT)),
        "scenarios": scenarios,
        "source_reports": source_reports,
        "signals": signals,
        "tags": tags,
    }


def upsert_entry(index: dict[str, Any], entry: dict[str, Any]) -> dict[str, Any]:
    issues = [issue for issue in index.get("issues", []) if issue.get("id") != entry["id"]]
    issues.append(entry)
    issues.sort(key=lambda issue: issue["id"])
    index["schema_version"] = 1
    index["updated_at"] = utc_now()
    index["issues"] = issues
    return index


def validate_index(
    index: dict[str, Any],
    repo_root: Path = REPO_ROOT,
    *,
    allow_missing_files: bool = False,
) -> list[str]:
    errors: list[str] = []
    if index.get("schema_version") != 1:
        errors.append("index.schema_version must be 1")
    seen: set[str] = set()
    for issue in index.get("issues", []):
        kb_id = issue.get("id", "")
        if not re.fullmatch(r"KB-\d{4}", kb_id):
            errors.append(f"{kb_id or '<missing>'}: id must match KB-####")
        if kb_id in seen:
            errors.append(f"{kb_id}: duplicate id")
        seen.add(kb_id)
        if issue.get("status") not in VALID_STATUSES:
            errors.append(f"{kb_id}: status must be one of {sorted(VALID_STATUSES)}")
        if not issue.get("title"):
            errors.append(f"{kb_id}: title is required")
        if not issue.get("category"):
            errors.append(f"{kb_id}: category is required")
        file_value = issue.get("file")
        if not file_value:
            errors.append(f"{kb_id}: file is required")
        elif not allow_missing_files and not (repo_root / file_value).is_file():
            errors.append(f"{kb_id}: file does not exist: {file_value}")
    return errors


def create_issue(args: argparse.Namespace) -> int:
    index = load_index()
    source_report = Path(args.source_report).resolve() if args.source_report else None
    source_report_reference = source_report_label(args.source_report)
    report = load_source_report(source_report)

    kb_id = args.kb_id or next_kb_id(index)
    title = args.title
    category = args.category or report.get("category") or "UNKNOWN"
    confidence = args.confidence or str(report.get("confidence") or "unknown")
    scenarios = list(dict.fromkeys(args.scenario + ([report["scenario"]] if report.get("scenario") else [])))
    source_reports = [source_report_reference] if source_report_reference else []
    signals = args.signal
    tags = list(dict.fromkeys(args.tag))
    created_at = utc_now()
    file_path = ISSUES_DIR / f"{kb_id}-{slugify(title)}.md"

    if file_path.exists() and not args.force:
        print(f"Refusing to overwrite existing file: {file_path}", file=sys.stderr)
        return 2

    symptom = args.symptom or report.get("summary") or ""
    root_cause = args.root_cause or report.get("summary") or ""
    fix = args.fix or _markdown_list(report.get("recommendations", []), "")
    markdown = render_markdown(
        kb_id=kb_id,
        title=title,
        status=args.status,
        category=category,
        severity=args.severity,
        confidence=confidence,
        created_at=created_at,
        owner=args.owner,
        scenarios=scenarios,
        source_reports=source_reports,
        tags=tags,
        symptom=symptom,
        signals=signals,
        root_cause=root_cause,
        fix=fix,
    )
    entry = build_entry(
        kb_id=kb_id,
        title=title,
        status=args.status,
        category=category,
        severity=args.severity,
        confidence=confidence,
        file_path=file_path,
        scenarios=scenarios,
        source_reports=source_reports,
        signals=signals,
        tags=tags,
    )
    new_index = upsert_entry(index, entry)

    errors = validate_index(new_index, allow_missing_files=True)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1

    if args.dry_run:
        print(markdown)
        print(json.dumps(entry, indent=2, sort_keys=True))
        return 0

    file_path.write_text(markdown)
    errors = validate_index(new_index)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    INDEX_PATH.write_text(json.dumps(new_index, indent=2, sort_keys=True) + "\n")
    print(f"Archived known issue {kb_id}: {file_path.relative_to(REPO_ROOT)}")
    return 0


def check_archive(_: argparse.Namespace) -> int:
    errors = validate_index(load_index())
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("Known issue archive OK")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    create = subparsers.add_parser("create", help="Create or update a known issue record")
    create.add_argument("--title", required=True)
    create.add_argument("--kb-id")
    create.add_argument("--category")
    create.add_argument("--status", choices=sorted(VALID_STATUSES), default="draft")
    create.add_argument("--severity", default="unknown")
    create.add_argument("--confidence")
    create.add_argument("--owner", default="")
    create.add_argument("--source-report")
    create.add_argument("--scenario", action="append", default=[])
    create.add_argument("--signal", action="append", default=[])
    create.add_argument("--tag", action="append", default=[])
    create.add_argument("--symptom")
    create.add_argument("--root-cause")
    create.add_argument("--fix")
    create.add_argument("--force", action="store_true")
    create.add_argument("--dry-run", action="store_true")
    create.set_defaults(func=create_issue)

    check = subparsers.add_parser("check", help="Validate the known issue archive")
    check.set_defaults(func=check_archive)

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
