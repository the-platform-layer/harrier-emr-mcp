from harrier_mcp.models.tool_contracts import (
    GetInvestigationReportRequest,
    GetInvestigationReportResponse,
)
from harrier_mcp.storage.local import InvestigationStore, get_default_store


def get_investigation_report(
    payload: GetInvestigationReportRequest | dict,
    *,
    store: InvestigationStore | None = None,
) -> GetInvestigationReportResponse:
    request = GetInvestigationReportRequest.model_validate(payload)
    report = (store or get_default_store()).get_report(request.investigation_id)

    if report is None:
        return GetInvestigationReportResponse(
            investigation_id=request.investigation_id,
            executive_summary="Investigation report was not found in configured storage.",
            technical_summary="Run harrier_start_emr_investigation before requesting the report.",
            diagnosis_report=None,
            human_report_markdown=None,
            timeline=[],
            evidence=[],
            findings=[],
            recommendations=[],
            validation_steps=[],
            rollback_plan=[],
        )

    return GetInvestigationReportResponse(
        investigation_id=report.investigation_id,
        executive_summary=report.executive_summary,
        technical_summary=report.technical_summary,
        diagnosis_report=report.diagnosis_report,
        human_report_markdown=report.diagnosis_report.human_report_markdown,
        timeline=report.timeline,
        evidence=report.evidence,
        findings=[item.model_dump(mode="json") for item in report.findings],
        recommendations=[item.model_dump(mode="json") for item in report.recommendations],
        validation_steps=_unique_step(
            step
            for recommendation in report.recommendations
            for step in recommendation.validation_steps
        ),
        rollback_plan=_unique_step(
            step for recommendation in report.recommendations for step in recommendation.rollback_steps
        ),
    )


def _unique_step(steps) -> list[str]:
    seen = set()
    unique = []
    for step in steps:
        if step not in seen:
            seen.add(step)
            unique.append(step)
    return unique
