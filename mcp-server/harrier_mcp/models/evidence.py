from datetime import datetime
from typing import Literal

from pydantic import BaseModel


EvidenceSeverity = Literal["low", "medium", "high", "critical"]


class EvidenceItem(BaseModel):
    id: str
    source: str
    source_uri: str | None = None
    timestamp: datetime | None = None
    severity: EvidenceSeverity = "medium"
    signal: str
    excerpt: str | None = None
    redacted: bool = True
    linked_finding: str | None = None

