def get_evidence(payload: dict) -> dict:
    return {
        "investigation_id": payload["investigation_id"],
        "evidence_type": payload.get("evidence_type", "all"),
        "evidence": [],
    }

