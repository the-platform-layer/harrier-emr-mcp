from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.finding import Finding
from harrier_mcp.models.recommendation import Recommendation


class DiagnosisPhase(str, Enum):
    INITIAL_TRIAGE = "Initial Triage"


class DiagnosisArea(str, Enum):
    INFRASTRUCTURE = "Infrastructure"
    DATA = "Data"
    SPARK_RUNTIME = "Spark Runtime"
    OBSERVABILITY = "Observability"
    CONFIGURATION = "Configuration"
    KUBERNETES = "Kubernetes"


class DiagnosisStatus(str, Enum):
    PASS = "PASS"
    ISSUE = "ISSUE"
    WARN = "WARN"
    UNKNOWN = "UNKNOWN"
    NOT_CHECKED = "NOT_CHECKED"


class DiagnosisConfidence(str, Enum):
    HIGH = "High"
    MEDIUM_HIGH = "Medium-High"
    MEDIUM = "Medium"
    LOW = "Low"


INITIAL_TRIAGE_NOTICE = (
    "These are initial triage checks, not the final root-cause analysis. "
    "Harrier uses them to decide which area to investigate in detail next."
)


class DiagnosisCheck(BaseModel):
    check_id: str
    name: str
    area: DiagnosisArea
    status: DiagnosisStatus = DiagnosisStatus.UNKNOWN
    summary: str = "This check has not been evaluated yet."
    evidence_ids: list[str] = Field(default_factory=list)


class DiagnosisAreaSummary(BaseModel):
    area: DiagnosisArea
    status: DiagnosisStatus = DiagnosisStatus.UNKNOWN
    summary: str = "Initial triage has not evaluated this area yet."
    checks: list[DiagnosisCheck] = Field(default_factory=list)


class DiagnosisReport(BaseModel):
    title: str = "Harrier Initial Diagnosis Report"
    phase: DiagnosisPhase = DiagnosisPhase.INITIAL_TRIAGE
    notice: str = INITIAL_TRIAGE_NOTICE
    final_root_cause_analysis: bool = False
    likely_area: DiagnosisArea | None = None
    most_suspicious_signal: str | None = None
    confidence: DiagnosisConfidence = DiagnosisConfidence.LOW
    area_summaries: list[DiagnosisAreaSummary] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)

    @classmethod
    def initial_triage(
        cls,
        *,
        runtime: str,
        root_cause_category: str | None = None,
        root_cause_confidence: float | None = None,
    ) -> "DiagnosisReport":
        return cls(
            most_suspicious_signal=_suspicious_signal(root_cause_category),
            confidence=_diagnosis_confidence(root_cause_confidence),
            area_summaries=_initial_area_summaries(runtime),
            next_steps=[
                "Use this initial triage map to choose the detailed investigation path.",
                "Do not treat this checklist as the final root-cause analysis.",
            ],
        )


class InvestigationReport(BaseModel):
    investigation_id: str
    executive_summary: str
    technical_summary: str
    diagnosis_report: DiagnosisReport = Field(default_factory=DiagnosisReport)
    root_cause: dict = Field(default_factory=dict)
    timeline: list[dict] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    recommendations: list[Recommendation] = Field(default_factory=list)
    pr_preview: dict = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


def _initial_area_summaries(runtime: str) -> list[DiagnosisAreaSummary]:
    areas = [
        DiagnosisArea.INFRASTRUCTURE,
        DiagnosisArea.DATA,
        DiagnosisArea.SPARK_RUNTIME,
        DiagnosisArea.OBSERVABILITY,
        DiagnosisArea.CONFIGURATION,
    ]
    if runtime == "emr_eks":
        areas.insert(2, DiagnosisArea.KUBERNETES)
    return [DiagnosisAreaSummary(area=area) for area in areas]


def _diagnosis_confidence(score: float | None) -> DiagnosisConfidence:
    if score is None:
        return DiagnosisConfidence.LOW
    if score >= 0.85:
        return DiagnosisConfidence.HIGH
    if score >= 0.65:
        return DiagnosisConfidence.MEDIUM_HIGH
    if score >= 0.4:
        return DiagnosisConfidence.MEDIUM
    return DiagnosisConfidence.LOW


def _suspicious_signal(root_cause_category: str | None) -> str | None:
    if root_cause_category in {None, "UNKNOWN"}:
        return None
    return root_cause_category
