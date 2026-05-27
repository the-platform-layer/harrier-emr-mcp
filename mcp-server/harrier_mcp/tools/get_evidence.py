from harrier_mcp.models.tool_contracts import GetEvidenceRequest, GetEvidenceResponse


def get_evidence(payload: GetEvidenceRequest | dict) -> GetEvidenceResponse:
    request = GetEvidenceRequest.model_validate(payload)
    return GetEvidenceResponse(
        investigation_id=request.investigation_id,
        evidence_type=request.evidence_type,
        evidence=[],
    )
