import asyncio

import pytest
from pydantic import ValidationError

from harrier_mcp.server import create_mcp_server, list_tools
from harrier_mcp.tools.prepare_pr import prepare_pr
from harrier_mcp.tools.start_investigation import start_emr_investigation


def test_list_tools_excludes_demo_scenario_tools():
    tools = list_tools()

    assert "harrier_start_emr_investigation" in tools
    assert "harrier_prepare_pr" in tools
    assert "harrier_run_demo_scenario" not in tools
    assert "harrier_list_supported_scenarios" not in tools


def test_start_investigation_static_response():
    result = start_emr_investigation(
        {
            "account_id": "111122223333",
            "region": "ap-southeast-2",
            "cluster_id": "j-XXXXXXXXXXXXX",
            "deploy_mode": "cluster",
            "job_state": "running",
        }
    )

    assert result.status == "completed"
    assert result.root_cause.category == "UNKNOWN"
    assert result.request["deploy_mode"] == "cluster"
    assert result.request["job_state"] == "running"


def test_start_investigation_rejects_invalid_account_id():
    with pytest.raises(ValidationError):
        start_emr_investigation(
            {
                "account_id": "not-an-account",
                "region": "ap-southeast-2",
                "cluster_id": "j-XXXXXXXXXXXXX",
            }
        )


def test_start_investigation_rejects_invalid_deploy_mode():
    with pytest.raises(ValidationError):
        start_emr_investigation(
            {
                "account_id": "111122223333",
                "region": "ap-southeast-2",
                "cluster_id": "j-XXXXXXXXXXXXX",
                "deploy_mode": "not-a-mode",
            }
        )


def test_start_investigation_rejects_invalid_job_state():
    with pytest.raises(ValidationError):
        start_emr_investigation(
            {
                "account_id": "111122223333",
                "region": "ap-southeast-2",
                "cluster_id": "j-XXXXXXXXXXXXX",
                "job_state": "stuck",
            }
        )


def test_prepare_pr_blocks_missing_report():
    result = prepare_pr(
        {
            "investigation_id": "inv-local-001",
            "repo": {
                "provider": "github",
                "owner": "acme",
                "name": "data-pipelines",
                "base_branch": "main",
            },
            "dry_run": True,
        }
    )

    assert result.status == "blocked"
    assert result.reason == "Investigation report was not found in configured storage."


def test_prepare_pr_blocks_non_dry_run():
    result = prepare_pr(
        {
            "investigation_id": "inv-local-001",
            "repo": {
                "provider": "github",
                "owner": "acme",
                "name": "data-pipelines",
                "base_branch": "main",
            },
            "dry_run": False,
        }
    )

    assert result.status == "blocked"


def test_mcp_server_registers_only_production_tools():
    async def run():
        server = create_mcp_server()
        tools = await server.list_tools()
        return sorted(tool.name for tool in tools)

    tools = asyncio.run(run())

    assert tools == [
        "harrier_get_evidence",
        "harrier_get_investigation_report",
        "harrier_prepare_pr",
        "harrier_start_emr_investigation",
    ]


def test_mcp_server_static_tool_call_path():
    async def run():
        server = create_mcp_server()
        result = await server.call_tool(
            "harrier_start_emr_investigation",
            {
                "account_id": "111122223333",
                "region": "ap-southeast-2",
                "cluster_id": "j-XXXXXXXXXXXXX",
                "deploy_mode": "client",
                "job_state": "running",
            },
        )
        return result[1]

    payload = asyncio.run(run())

    assert payload["status"] == "completed"
    assert payload["root_cause"]["category"] == "UNKNOWN"
    assert payload["request"]["deploy_mode"] == "client"
    assert payload["request"]["job_state"] == "running"


def test_mcp_server_running_delay_tool_call_path():
    async def run():
        server = create_mcp_server()
        result = await server.call_tool(
            "harrier_start_emr_investigation",
            {
                "account_id": "111122223333",
                "region": "ap-southeast-2",
                "cluster_id": "j-XXXXXXXXXXXXX",
                "job_state": "running",
                "diagnostic_signals": {
                    "pending_containers": 3,
                    "yarn_memory_available_percent": 8,
                },
            },
        )
        return result[1]

    payload = asyncio.run(run())

    assert payload["root_cause"]["category"] == "RUNNING_JOB_RESOURCE_DELAY"
    assert payload["evidence_summary"]
