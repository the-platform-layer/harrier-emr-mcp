from harrier_mcp.models.tool_contracts import (
    GetInvestigationReportRequest,
    GetInvestigationReportResponse,
)


def get_investigation_report(
    payload: GetInvestigationReportRequest | dict,
) -> GetInvestigationReportResponse:
    request = GetInvestigationReportRequest.model_validate(payload)
    return GetInvestigationReportResponse(
        investigation_id=request.investigation_id,
        executive_summary="Static placeholder report.",
        technical_summary="AWS collectors and classifiers are implemented in later slices.",
        timeline=[],
        evidence=[],
        findings=[],
        recommendations=[],
        validation_steps=[],
        rollback_plan=[],
    )
