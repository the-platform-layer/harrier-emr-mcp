"""MCP server entry point placeholder.

Drop 1 will expose Streamable HTTP MCP tools for AWS DevOps Agent. The first
implementation slice keeps tool behavior deterministic and typed before adding
AWS collectors.
"""

from harrier_mcp.tools.get_evidence import get_evidence
from harrier_mcp.tools.get_report import get_investigation_report
from harrier_mcp.tools.prepare_pr import prepare_pr
from harrier_mcp.tools.start_investigation import start_emr_investigation

TOOLS = {
    "harrier_start_emr_investigation": start_emr_investigation,
    "harrier_get_investigation_report": get_investigation_report,
    "harrier_get_evidence": get_evidence,
    "harrier_prepare_pr": prepare_pr,
}


def list_tools() -> list[str]:
    return sorted(TOOLS)

