"""Local investigation report storage."""

from __future__ import annotations

import os
from pathlib import Path
from tempfile import gettempdir
from typing import Protocol

from harrier_mcp.models.report import InvestigationReport


class InvestigationStore(Protocol):
    def save_report(self, report: InvestigationReport) -> None:
        """Persist an investigation report."""

    def get_report(self, investigation_id: str) -> InvestigationReport | None:
        """Return an investigation report when present."""


class MemoryInvestigationStore:
    def __init__(self) -> None:
        self._reports: dict[str, InvestigationReport] = {}

    def save_report(self, report: InvestigationReport) -> None:
        self._reports[report.investigation_id] = report

    def get_report(self, investigation_id: str) -> InvestigationReport | None:
        return self._reports.get(investigation_id)


class LocalInvestigationStore:
    def __init__(self, base_dir: Path | str | None = None) -> None:
        self.base_dir = Path(base_dir or _default_store_dir())

    def save_report(self, report: InvestigationReport) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        path = self._path_for(report.investigation_id)
        path.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    def get_report(self, investigation_id: str) -> InvestigationReport | None:
        path = self._path_for(investigation_id)
        if not path.exists():
            return None
        return InvestigationReport.model_validate_json(path.read_text(encoding="utf-8"))

    def _path_for(self, investigation_id: str) -> Path:
        safe_id = "".join(char for char in investigation_id if char.isalnum() or char in "-_")
        return self.base_dir / f"{safe_id}.json"


_DEFAULT_STORE: InvestigationStore | None = None


def get_default_store() -> InvestigationStore:
    global _DEFAULT_STORE
    if _DEFAULT_STORE is None:
        _DEFAULT_STORE = LocalInvestigationStore()
    return _DEFAULT_STORE


def set_default_store(store: InvestigationStore | None) -> None:
    global _DEFAULT_STORE
    _DEFAULT_STORE = store


def _default_store_dir() -> Path:
    configured = os.getenv("HARRIER_LOCAL_STORE_DIR")
    if configured:
        return Path(configured)
    return Path(gettempdir()) / "harrier-emr-mcp" / "investigations"
