from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class Card(BaseModel):
    ticker: str
    score: int = Field(ge=-5, le=5)
    confidence: float = Field(ge=0, le=1)
    thesis: str
    evidence: list[str] = Field(default_factory=list, max_length=5)
    key_risk: str = ""


class AnalystReport(BaseModel):
    analyst: str
    as_of: str
    market_view: str = ""
    cards: list[Card]
    sources: list[str] = Field(default_factory=list)

    def by_ticker(self) -> dict[str, Card]:
        return {c.ticker: c for c in self.cards}


class Candidate(BaseModel):
    ticker: str
    conviction: int = Field(ge=1, le=10)
    expected_return_30d: float
    thesis: str
    why_over_next_best: str = ""
    catalyst: str = "none"
    invalidation: str = ""

    @field_validator("expected_return_30d")
    @classmethod
    def sane(cls, v: float) -> float:
        if v > 1.5:  # model wrote 7 meaning 7%
            v = v / 100
        return v


class CEODecision(BaseModel):
    as_of: str
    market_regime: str = ""
    ranked: list[Candidate]
    notes: str = ""
