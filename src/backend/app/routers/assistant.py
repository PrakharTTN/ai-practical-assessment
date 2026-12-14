from typing import Annotated

from fastapi import APIRouter, Depends

from app.config import settings
from app.deps import get_current_user
from app.exceptions import AppError
from app.models import User
from app.schemas.assistant import (
    AnswerOut,
    AskRequest,
    AskResponse,
    EvidenceOut,
    RetrievalInfo,
)
from app.services.assistant.ask import ask
from app.services.rag.retriever import KnowledgeBaseUnavailableError

router = APIRouter(prefix="/assistant", tags=["assistant"])


# Sync handler on purpose: embedding and the model call block, so FastAPI runs it in a worker thread.
@router.post("/ask", response_model=AskResponse)
def ask_question(
    body: AskRequest,
    _current_user: Annotated[User, Depends(get_current_user)],
) -> AskResponse:
    question = body.question.strip()
    if not question:
        raise AppError(
            error="validation_error",
            message="Request validation failed",
            status_code=422,
            details={"question": ["Question must not be blank"]},
        )

    try:
        result = ask(question)
    except KnowledgeBaseUnavailableError as exc:
        raise AppError(
            error="knowledge_base_unavailable",
            message=str(exc),
            status_code=503,
        ) from exc

    answer = result.answer
    return AskResponse(
        question=question,
        retrieval=RetrievalInfo(
            mode="hybrid" if settings.rag_hybrid_enabled else "dense",
            top_k=settings.rag_top_k,
            min_score=settings.rag_min_score,
        ),
        evidence_found=result.retrieval.grounded,
        evidence=[
            EvidenceOut(
                chunk_id=c.chunk_id,
                source=c.source,
                section=c.section,
                text=c.text,
                score=c.score,
                keyword_score=c.keyword_score,
            )
            for c in result.retrieval.chunks
        ],
        answer=None
        if answer is None
        else AnswerOut(
            status=answer.status,
            answer=answer.answer,
            citations=[c.chunk_id for c in answer.citations],
            reason=answer.reason,
        ),
        answer_error=result.answer_error,
    )
