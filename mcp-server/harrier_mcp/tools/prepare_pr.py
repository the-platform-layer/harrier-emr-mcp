from harrier_mcp.config import HarrierConfig
from harrier_mcp.github.client import GitHubClient, RestGitHubClient
from harrier_mcp.github.pr_generator import create_pull_request, generate_pr_preview
from harrier_mcp.models.tool_contracts import PreparePrRequest, PreparePrResponse
from harrier_mcp.safety.redaction import redact
from harrier_mcp.storage.local import InvestigationStore, get_default_store


def prepare_pr(
    payload: PreparePrRequest | dict,
    *,
    store: InvestigationStore | None = None,
    config: HarrierConfig | None = None,
    github_client: GitHubClient | None = None,
) -> PreparePrResponse:
    request = PreparePrRequest.model_validate(payload)
    report = (store or get_default_store()).get_report(request.investigation_id)
    if report is None:
        return PreparePrResponse(
            status="blocked",
            reason="Investigation report was not found in configured storage.",
        )

    if request.dry_run:
        return generate_pr_preview(report, request)

    effective_config = config or HarrierConfig.from_env()
    block_reason = _pr_creation_block_reason(request, effective_config)
    if block_reason:
        return PreparePrResponse(status="blocked", reason=block_reason)

    client = github_client
    if client is None:
        if not effective_config.github_token:
            return PreparePrResponse(
                status="blocked",
                reason="GitHub token is required for dry_run=false PR creation.",
            )
        client = RestGitHubClient(
            effective_config.github_token,
            api_url=effective_config.github_api_url,
        )

    try:
        return create_pull_request(report, request, client)
    except Exception as exc:  # pragma: no cover - exercised through mocked client in tests
        return PreparePrResponse(
            status="blocked",
            reason=redact(f"GitHub PR creation failed: {exc}"),
        )


def _pr_creation_block_reason(
    request: PreparePrRequest,
    config: HarrierConfig,
) -> str | None:
    if request.repo.provider != "github":
        return "PR creation currently supports GitHub repositories only."
    if not request.allow_pr_creation:
        return "dry_run=false requires explicit allow_pr_creation=true in the request."
    if not config.allow_pr_creation:
        return "PR creation is disabled by server configuration."
    if not _repo_is_allowlisted(request.repo.owner, request.repo.name, config.pr_repo_allowlist):
        return (
            f"Repository {request.repo.owner}/{request.repo.name} is not in "
            "HARRIER_PR_REPO_ALLOWLIST."
        )
    return None


def _repo_is_allowlisted(owner: str, name: str, allowlist: list[str]) -> bool:
    target = f"{owner}/{name}".lower()
    return target in {item.lower() for item in allowlist}
