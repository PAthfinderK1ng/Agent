from typing import Literal

from pydantic import BaseModel, Field


class CheckRequest(BaseModel):
    claim: str


class EvidenceItem(BaseModel):
    page: str
    quote: str
    url: str


class CheckResponse(BaseModel):
    verdict: Literal["true", "false", "uncertain"]
    evidence: list[EvidenceItem]
    notes: str
    confidence: float = Field(..., ge=0.0, le=1.0)
