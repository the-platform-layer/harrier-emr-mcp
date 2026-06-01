#!/usr/bin/env python3
"""Run a deterministic no-AWS Harrier investigation sample."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from harrier_mcp.storage.local import LocalInvestigationStore
from harrier_mcp.tools.start_investigation import InvestigationServices, start_emr_investigation


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a local Harrier sample investigation")
    parser.add_argument(
        "request",
        nargs="?",
        default="examples/local/running-resource-delay.json",
        help="Sample investigation request JSON",
    )
    parser.add_argument(
        "--out-dir",
        default=".harrier-local/samples",
        help="Output directory for response and markdown report",
    )
    parser.add_argument(
        "--investigation-id",
        default="inv-local-sample-resource-delay",
        help="Stable investigation id for repeatable examples",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    request_path = Path(args.request)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    payload = json.loads(request_path.read_text(encoding="utf-8"))
    store = LocalInvestigationStore(out_dir / "store")
    response = start_emr_investigation(
        payload,
        services=InvestigationServices(
            store=store,
            investigation_id_factory=lambda: args.investigation_id,
        ),
    )
    report = store.get_report(response.investigation_id)
    if report is None:
        raise RuntimeError(f"Report was not written: {response.investigation_id}")

    response_path = out_dir / f"{response.investigation_id}-response.json"
    report_path = out_dir / f"{response.investigation_id}-report.md"
    response_path.write_text(response.model_dump_json(indent=2), encoding="utf-8")
    report_path.write_text(report.diagnosis_report.human_report_markdown, encoding="utf-8")

    print(f"Investigation: {response.investigation_id}")
    print(f"Root cause:    {response.root_cause.category}")
    print(f"Response:      {response_path}")
    print(f"Report:        {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
