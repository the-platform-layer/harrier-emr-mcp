from harrier_mcp.models.tool_contracts import PreparePrRequest, PreparePrResponse


def prepare_pr(payload: PreparePrRequest | dict) -> PreparePrResponse:
    request = PreparePrRequest.model_validate(payload)
    if not request.dry_run:
        return PreparePrResponse(
            status="blocked",
            reason="PR creation is disabled until an approved repository allowlist is configured.",
        )

    return PreparePrResponse(
        status="prepared",
        branch=f"harrier/{request.investigation_id}",
        files_to_change=[],
        diff_summary=[],
        pr_title=f"chore: add Harrier investigation report for {request.investigation_id}",
        pr_body="Static placeholder PR preview.",
    )
