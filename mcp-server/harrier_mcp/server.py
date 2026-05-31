"""MCP server entry point.

Slice 1 registers the production Harrier tools with the Python MCP SDK while
keeping responses deterministic until AWS collectors are added.
"""

from typing import Any, Literal

from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from harrier_mcp.config import HarrierConfig
from harrier_mcp.models.investigation import (
    RepoContext,
    RunningJobDiagnosticSignals,
    SparkDeployMode,
    SparkJobState,
    SparkRuntime,
    TimeWindow,
)
from harrier_mcp.models.tool_contracts import (
    GetEvidenceRequest,
    GetInvestigationReportRequest,
    PreparePrRepoContext,
    PreparePrRequest,
    StartInvestigationRequest,
)
from harrier_mcp.tools.get_evidence import get_evidence
from harrier_mcp.tools.get_report import get_investigation_report
from harrier_mcp.tools.prepare_pr import prepare_pr
from harrier_mcp.tools.start_investigation import start_emr_investigation

PRODUCTION_TOOL_NAMES = (
    "harrier_start_emr_investigation",
    "harrier_get_investigation_report",
    "harrier_get_evidence",
    "harrier_prepare_pr",
)


def list_tools() -> list[str]:
    return sorted(PRODUCTION_TOOL_NAMES)


def create_mcp_server(config: HarrierConfig | None = None) -> FastMCP:
    config = config or HarrierConfig()
    server = FastMCP(
        "harrier-emr-mcp",
        instructions=(
            "Harrier is a headless EMR/Spark troubleshooting MCP server for "
            "AWS DevOps Agent. Use its tools to collect structured evidence, "
            "produce RCA summaries, and prepare safe PR previews."
        ),
        host=config.host,
        port=config.port,
        streamable_http_path=config.streamable_http_path,
    )

    @server.custom_route("/health", methods=["GET"])
    async def _health(request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "service": "harrier-emr-mcp"})

    @server.tool(name="harrier_start_emr_investigation")
    def _start_emr_investigation(
        account_id: str,
        region: str,
        runtime: SparkRuntime = "emr_ec2",
        target: dict[str, Any] | None = None,
        cluster_id: str | None = None,
        deploy_mode: SparkDeployMode = "unknown",
        job_state: SparkJobState = "unknown",
        yarn_application_id: str | None = None,
        application_id: str | None = None,
        step_id: str | None = None,
        time_window: TimeWindow | None = None,
        repo: RepoContext | None = None,
        database_connection: str | None = None,
        diagnostic_signals: RunningJobDiagnosticSignals | None = None,
        create_pr: bool = False,
    ) -> dict[str, Any]:
        """Start an EMR/Spark investigation and return the current best diagnosis."""

        response = start_emr_investigation(
            StartInvestigationRequest(
                account_id=account_id,
                region=region,
                runtime=runtime,
                target=target,
                cluster_id=cluster_id,
                deploy_mode=deploy_mode,
                job_state=job_state,
                yarn_application_id=yarn_application_id,
                application_id=application_id,
                step_id=step_id,
                time_window=time_window,
                repo=repo,
                database_connection=database_connection,
                diagnostic_signals=diagnostic_signals,
                create_pr=create_pr,
            )
        )
        return response.model_dump(mode="json")

    @server.tool(name="harrier_get_investigation_report")
    def _get_investigation_report(
        investigation_id: str,
        format: Literal["json", "markdown"] = "json",
    ) -> dict[str, Any]:
        """Return the full report for an investigation."""

        response = get_investigation_report(
            GetInvestigationReportRequest(
                investigation_id=investigation_id,
                format=format,
            )
        )
        return response.model_dump(mode="json")

    @server.tool(name="harrier_get_evidence")
    def _get_evidence(
        investigation_id: str,
        evidence_type: Literal[
            "driver_logs",
            "executor_logs",
            "controller_logs",
            "metrics",
            "spark",
            "iam",
            "code",
            "db",
            "all",
        ] = "all",
        severity: Literal["low", "medium", "high", "critical"] | None = None,
    ) -> dict[str, Any]:
        """Return filtered evidence for an investigation."""

        response = get_evidence(
            GetEvidenceRequest(
                investigation_id=investigation_id,
                evidence_type=evidence_type,
                severity=severity,
            )
        )
        return response.model_dump(mode="json")

    @server.tool(name="harrier_prepare_pr")
    def _prepare_pr(
        investigation_id: str,
        repo: PreparePrRepoContext,
        recommendation_ids: list[str] | None = None,
        dry_run: bool = True,
        allow_pr_creation: bool = False,
    ) -> dict[str, Any]:
        """Prepare a PR preview or create an allowlisted GitHub PR."""

        response = prepare_pr(
            PreparePrRequest(
                investigation_id=investigation_id,
                repo=repo,
                recommendation_ids=recommendation_ids or [],
                dry_run=dry_run,
                allow_pr_creation=allow_pr_creation,
            ),
            config=config,
        )
        return response.model_dump(mode="json")

    return server


mcp = create_mcp_server()


def main() -> None:
    config = HarrierConfig.from_env()
    create_mcp_server(config).run(transport=config.transport)


if __name__ == "__main__":
    main()
