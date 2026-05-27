from pydantic import BaseModel, Field

from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.finding import Finding
from harrier_mcp.models.recommendation import Recommendation


class InvestigationReport(BaseModel):
    investigation_id: str
    executive_summary: str
    technical_summary: str
    root_cause: dict = Field(default_factory=dict)
    timeline: list[dict] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    recommendations: list[Recommendation] = Field(default_factory=list)
    pr_preview: dict = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)

