from harrier_mcp.analyzers.running_job_delay import analyze_running_job_delay
from harrier_mcp.models.tool_contracts import (
    RootCauseSummary,
    StartInvestigationRequest,
    StartInvestigationResponse,
)


def start_emr_investigation(payload: StartInvestigationRequest | dict) -> StartInvestigationResponse:
    request = StartInvestigationRequest.model_validate(payload)
    running_job_analysis = analyze_running_job_delay(request)
    if running_job_analysis is not None:
        return StartInvestigationResponse(
            investigation_id="inv-local-001",
            status="completed",
            root_cause=running_job_analysis.root_cause,
            evidence_summary=running_job_analysis.evidence_summary,
            recommendations=running_job_analysis.recommendations,
            next_tools=[
                "harrier_get_investigation_report",
                "harrier_get_evidence",
                "harrier_prepare_pr",
            ],
            request=request.model_dump(mode="json"),
        )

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
