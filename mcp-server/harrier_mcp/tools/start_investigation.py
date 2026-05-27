from harrier_mcp.models.investigation import InvestigationInput


def start_emr_investigation(payload: dict) -> dict:
    request = InvestigationInput.model_validate(payload)
    return {
        "investigation_id": "inv-local-001",
        "status": "completed",
        "root_cause": {
            "category": "UNKNOWN",
            "summary": "Static placeholder result. AWS collectors are implemented in later slices.",
            "confidence": 0.0,
            "affected_component": "unknown",
        },
        "evidence_summary": [],
        "recommendations": [],
        "next_tools": [
            "harrier_get_investigation_report",
            "harrier_get_evidence",
            "harrier_prepare_pr",
        ],
        "request": request.model_dump(mode="json"),
    }

