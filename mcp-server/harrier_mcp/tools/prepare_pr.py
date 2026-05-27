from harrier_mcp.github.pr_generator import generate_pr_preview
from harrier_mcp.models.tool_contracts import PreparePrRequest, PreparePrResponse
from harrier_mcp.storage.local import InvestigationStore, get_default_store


def prepare_pr(
    payload: PreparePrRequest | dict,
    *,
    store: InvestigationStore | None = None,
) -> PreparePrResponse:
    request = PreparePrRequest.model_validate(payload)
    if not request.dry_run:
        return PreparePrResponse(
            status="blocked",
            reason="PR creation is disabled until an approved repository allowlist is configured.",
        )

    report = (store or get_default_store()).get_report(request.investigation_id)
    if report is None:
        return PreparePrResponse(
            status="blocked",
            reason="Investigation report was not found in local storage.",
        )

    return generate_pr_preview(report, request)
