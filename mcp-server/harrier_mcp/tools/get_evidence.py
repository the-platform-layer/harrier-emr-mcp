from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.tool_contracts import GetEvidenceRequest, GetEvidenceResponse
from harrier_mcp.storage.local import InvestigationStore, get_default_store


def get_evidence(
    payload: GetEvidenceRequest | dict,
    *,
    store: InvestigationStore | None = None,
) -> GetEvidenceResponse:
    request = GetEvidenceRequest.model_validate(payload)
    report = (store or get_default_store()).get_report(request.investigation_id)
    evidence = [] if report is None else _filter_evidence(report.evidence, request)

    return GetEvidenceResponse(
        investigation_id=request.investigation_id,
        evidence_type=request.evidence_type,
        evidence=evidence,
    )


def _filter_evidence(evidence: list[EvidenceItem], request: GetEvidenceRequest) -> list[EvidenceItem]:
    filtered = evidence
    if request.evidence_type != "all":
        filtered = [item for item in filtered if item.source == request.evidence_type]
    if request.severity is not None:
        filtered = [item for item in filtered if item.severity == request.severity]
    return filtered
