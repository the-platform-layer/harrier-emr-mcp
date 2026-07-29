"""Typed MCP tool contracts for Harrier."""

from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from harrier_mcp.models.evidence import EvidenceItem, EvidenceSeverity
from harrier_mcp.models.finding import FindingCategory
from harrier_mcp.models.investigation import InvestigationInput, RepoContext
from harrier_mcp.models.recommendation import RecommendationType
from harrier_mcp.models.report import DiagnosisReport


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RootCauseSummary(StrictModel):
    category: FindingCategory
    summary: str
    confidence: float = Field(ge=0, le=1)
    affected_component: str


class EvidenceSummary(StrictModel):
    source: str
    signal: str
    severity: EvidenceSeverity


class RecommendationSummary(StrictModel):
    type: RecommendationType
    title: str
    risk: Literal["low", "medium", "high"]
    pr_ready: bool


class StartInvestigationRequest(InvestigationInput):
    model_config = ConfigDict(extra="forbid")


class StartInvestigationResponse(StrictModel):
    investigation_id: str
    status: Literal["running", "completed", "failed"]
    root_cause: RootCauseSummary
    diagnosis_report: DiagnosisReport | None = None
    evidence_summary: list[EvidenceSummary] = Field(default_factory=list)
    recommendations: list[RecommendationSummary] = Field(default_factory=list)
    next_tools: list[str] = Field(default_factory=list)
    request: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class GetInvestigationReportRequest(StrictModel):
    investigation_id: str
    format: Literal["json", "markdown"] = "json"


class GetInvestigationReportResponse(StrictModel):
    investigation_id: str
    executive_summary: str
    technical_summary: str
    diagnosis_report: DiagnosisReport | None = None
    human_report_markdown: str | None = None
    timeline: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    findings: list[dict[str, Any]] = Field(default_factory=list)
    recommendations: list[dict[str, Any]] = Field(default_factory=list)
    validation_steps: list[str] = Field(default_factory=list)
    rollback_plan: list[str] = Field(default_factory=list)


EvidenceType = Literal[
    "driver_logs",
    "executor_logs",
    "controller_logs",
    "metrics",
    "spark",
    "iam",
    "code",
    "db",
    "all",
]


class GetEvidenceRequest(StrictModel):
    investigation_id: str
    evidence_type: EvidenceType = "all"
    severity: EvidenceSeverity | None = None


class GetEvidenceResponse(StrictModel):
    investigation_id: str
    evidence_type: EvidenceType
    evidence: list[EvidenceItem] = Field(default_factory=list)


class PreparePrRepoContext(StrictModel):
    provider: Literal["github", "gitlab"] = "github"
    owner: str
    name: str
    base_branch: str = Field(default="main", validation_alias=AliasChoices("base_branch", "branch"))


class PreparePrRequest(StrictModel):
    investigation_id: str
    repo: PreparePrRepoContext
    recommendation_ids: list[str] = Field(default_factory=list)
    dry_run: bool = True
    allow_pr_creation: bool = False


class DiffSummary(StrictModel):
    file: str
    change: str


class PreparePrResponse(StrictModel):
    status: Literal["prepared", "created", "blocked"]
    branch: str | None = None
    files_to_change: list[str] = Field(default_factory=list)
    diff_summary: list[DiffSummary] = Field(default_factory=list)
    pr_title: str | None = None
    pr_body: str | None = None
    pr_url: str | None = None
    reason: str | None = None


def repo_context_from_prepare_pr(repo: PreparePrRepoContext) -> RepoContext:
    return RepoContext(
        provider=repo.provider,
        owner=repo.owner,
        name=repo.name,
        branch=repo.base_branch,
    )
