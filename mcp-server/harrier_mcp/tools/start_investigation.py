from harrier_mcp.models.tool_contracts import (
    RootCauseSummary,
    StartInvestigationRequest,
    StartInvestigationResponse,
)


def start_emr_investigation(payload: StartInvestigationRequest | dict) -> StartInvestigationResponse:
    request = StartInvestigationRequest.model_validate(payload)
    return StartInvestigationResponse(
        investigation_id="inv-local-001",
        status="completed",
        root_cause=RootCauseSummary(
            category="UNKNOWN",
            summary="Static placeholder result. AWS collectors are implemented in later slices.",
            confidence=0.0,
            affected_component="unknown",
        ),
        evidence_summary=[],
        recommendations=[],
        next_tools=[
            "harrier_get_investigation_report",
            "harrier_get_evidence",
            "harrier_prepare_pr",
        ],
        request=request.model_dump(mode="json"),
    )
