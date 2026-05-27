from harrier_mcp.server import list_tools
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
        }
    )

    assert result["status"] == "completed"
    assert result["root_cause"]["category"] == "UNKNOWN"

