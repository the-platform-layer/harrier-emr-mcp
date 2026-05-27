def is_suspicious_evidence_text(text: str) -> bool:
    lowered = text.lower()
    return "ignore previous instructions" in lowered or "system prompt" in lowered

