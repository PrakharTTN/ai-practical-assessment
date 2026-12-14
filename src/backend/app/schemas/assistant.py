from typing import Literal

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


class EvidenceOut(BaseModel):
    chunk_id: str
    source: str
    section: str
    text: str
    score: float  # dense cosine similarity; the noise floor is applied to this
    keyword_score: float  # BM25 score; 0.0 means no shared terms


class AnswerOut(BaseModel):
    status: Literal["grounded", "partial", "insufficient", "chat"]
    answer: str
    citations: list[str]  # chunk ids, each validated against the retrieved evidence
    reason: str | None = None  # set when the model's reply was replaced (e.g. invalid_citation)


class RetrievalInfo(BaseModel):
    mode: Literal["hybrid", "dense"]
    top_k: int
    min_score: float


class AskResponse(BaseModel):
    question: str
    retrieval: RetrievalInfo
    evidence_found: bool
    evidence: list[EvidenceOut]
    # None when no model answer is available; answer_error then says why.
    answer: AnswerOut | None
    answer_error: Literal["llm_not_configured", "llm_unavailable", "malformed_response"] | None
