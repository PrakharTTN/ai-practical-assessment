import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.deps import get_current_user
from app.exceptions import AppError
from app.models import User
from app.schemas.assistant import (
    ActionDecision,
    ActionResultOut,
    AnswerOut,
    AskRequest,
    AskResponse,
    EvidenceOut,
    PersonChoice,
    ProposalOut,
    RetrievalInfo,
)
from app.services import pending_actions
from app.services.assistant.ask import ask
from app.services.assistant.memory import memory as chat_memory
from app.services.assistant.memory import render as render_history
from app.services.assistant.grounded_answer import small_talk_reply
from app.services.rag.retriever import KnowledgeBaseUnavailableError
from app.services.user_lookup import MAX_CHOICES, people_query, search_users

router = APIRouter(prefix="/assistant", tags=["assistant"])


def _people_response(question: str, query: str, matches: list[User]) -> AskResponse:
    shown = matches[:MAX_CHOICES]
    if len(matches) == 1:
        text = f"I found one person matching \"{query}\". Choose them to set the assignee."
    else:
        text = f"I found {len(matches)} people matching \"{query}\". Choose one."
    if len(matches) > len(shown):
        text += " Showing the first 8. Type more of the name or the email to narrow this down."
    return AskResponse(
        question=question,
        retrieval=RetrievalInfo(
            mode="hybrid" if settings.rag_hybrid_enabled else "dense",
            top_k=settings.rag_top_k,
            min_score=settings.rag_min_score,
        ),
        evidence_found=False,
        evidence=[],
        answer=AnswerOut(status="chat", answer=text, citations=[], reason=None),
        answer_error=None,
        choices=[
            PersonChoice(id=user.id, name=user.name, email=user.email, role=user.role.value)
            for user in shown
        ],
    )


# Sync handler on purpose: embedding and the model call block, so FastAPI runs it in a worker thread.
@router.post("/ask", response_model=AskResponse)
def ask_question(
    body: AskRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> AskResponse:
    question = body.question.strip()
    if not question:
        raise AppError(
            error="validation_error",
            message="Request validation failed",
            status_code=422,
            details={"question": ["Question must not be blank"]},
        )

    # Without a conversation id there is no earlier turn to refer back to, and a proposal cannot be confirmed later.
    conversation = body.conversation_id
    history = render_history(chat_memory.recent(current_user.id, conversation)) if conversation else None

    # A greeting stays a greeting, even when a user's name contains the same word.
    query = None if small_talk_reply(question) is not None else people_query(question)
    if query is not None:
        matches = search_users(db, query)
        if matches:
            response = _people_response(question, query, matches)
            if conversation:
                chat_memory.add(
                    current_user.id,
                    conversation,
                    question,
                    response.answer.answer if response.answer else "",
                    notes=[_choices_note(query, matches)],
                )
            return response

    assignee_note = None
    if body.assignee_id is not None:
        picked = db.get(User, body.assignee_id)
        if picked is not None:
            assignee_note = f"The user has selected {picked.name} ({picked.email}), user id {picked.id}, as the assignee."

    try:
        result = ask(
            question,
            actor_id=current_user.id,
            conversation_id=conversation or str(uuid.uuid4()),
            assignee_note=assignee_note,
            history=history,
        )
    except KnowledgeBaseUnavailableError as exc:
        raise AppError(
            error="knowledge_base_unavailable",
            message=str(exc),
            status_code=503,
        ) from exc

    answer = result.answer
    if conversation and answer is not None and answer.answer:
        chat_memory.add(current_user.id, conversation, question, answer.answer, notes=result.tool_notes)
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
        proposal=ProposalOut(**result.proposal) if result.proposal else None,
    )


@router.post("/actions/{pending_id}", response_model=ActionResultOut)
def decide_action(
    pending_id: str,
    body: ActionDecision,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> ActionResultOut:
    """Apply or drop a change the assistant proposed. Only the user's own choice reaches this route."""
    if body.decision == "cancel":
        pending_actions.cancel(db, current_user, body.conversation_id, pending_id)
        message = "Cancelled. Nothing was changed."
    else:
        outcome = pending_actions.confirm(db, current_user, body.conversation_id, pending_id)
        message = pending_actions.describe(outcome["action"], outcome["result"])
    # Record the outcome so follow-up questions can refer to the ticket that was just created or changed.
    chat_memory.add(
        current_user.id,
        body.conversation_id,
        f"[{body.decision} the proposed change]",
        message,
        notes=[message],
    )
    return ActionResultOut(ok=True, message=message)


def _choices_note(query: str, matches: list[User]) -> str:
    listed = "; ".join(f"user id {u.id} {u.name} ({u.email})" for u in matches[:MAX_CHOICES])
    return f'people matching "{query}": {listed}'
