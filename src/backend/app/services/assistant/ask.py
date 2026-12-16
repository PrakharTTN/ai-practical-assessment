"""One question in, an answer out. Three routes, tried in this order:

1. Small talk ("hi") gets a canned reply. No search, no model.
2. Ticket questions: when a Gemini key is configured and the caller is known, the model may call
   the ticket tools (MCP) as the signed-in user. If it calls one, that is the answer.
3. Knowledge-base questions: retrieval runs and a grounded answer is validated against it.

Retrieval always runs on route 3, so evidence can be inspected even before a Gemini key is set up.
If the model is not configured, unreachable, or returns something unusable, ``answer`` is None and
``answer_error`` says which, instead of failing the whole request.
"""

import re
from dataclasses import dataclass
from typing import Literal

from app.config import settings
from app.services.assistant.gemini_client import (
    LLMClient,
    LLMUnavailableError,
    ToolCallingClient,
    get_default_client,
)
from app.services.assistant.grounded_answer import (
    AssistantAnswer,
    MalformedLLMResponseError,
    answer_from_retrieval,
    small_talk_reply,
)
from app.services.assistant.tool_agent import run_ticket_tools
from app.services.rag.retriever import RetrievalResult, retrieve

AnswerError = Literal["llm_not_configured", "llm_unavailable", "malformed_response"]
TOOL_NO_REPLY = "I couldn't finish that. Please try again."

# A request to act on a ticket ("can you create a new ticket", "assign ticket 4 to John").
# Questions ("How do I create a ticket?") do not match, so they still go to the knowledge base.
_TICKET_ACTION = re.compile(
    r"^\s*(?:(?:can|could|would|will)\s+you|please|pls|help\s+me|i\s+(?:want|need|would\s+like)\s+(?:you\s+)?to"
    r"|i'?d\s+like\s+(?:you\s+)?to)?\s*"
    r"(?:create|open|raise|log|make|update|change|assign|reassign|close|resolve|reopen|comment|add)\b"
    r".*\btickets?\b",
    re.IGNORECASE,
)


def is_ticket_action(question: str) -> bool:
    return _TICKET_ACTION.match(question) is not None


@dataclass(frozen=True)
class AskResult:
    retrieval: RetrievalResult
    answer: AssistantAnswer | None
    answer_error: AnswerError | None
    proposal: dict[str, str] | None = None  # a change waiting for the user's confirmation
    tool_notes: tuple[str, ...] = ()  # ticket lookups behind the answer, kept for follow-up questions


def _tool_client(llm: LLMClient | None) -> ToolCallingClient | None:
    """The model to use for ticket tools, or None when tools are not available."""
    if llm is not None:
        return llm if isinstance(llm, ToolCallingClient) else None
    if not settings.gemini_api_key:
        return None
    client = get_default_client()
    return client if isinstance(client, ToolCallingClient) else None


def ask(
    question: str,
    *,
    llm: LLMClient | None = None,
    actor_id: int | None = None,
    conversation_id: str | None = None,
    assignee_note: str | None = None,
    history: str | None = None,
) -> AskResult:
    # Greetings are not searches. Skip retrieval so a "Hi" cannot surface documents.
    spoken = small_talk_reply(question)
    if spoken is not None:
        return AskResult(
            retrieval=RetrievalResult(query=question.strip(), chunks=[]),
            answer=AssistantAnswer(status="chat", answer=spoken, citations=()),
            answer_error=None,
        )

    tool_text = ""
    tool_notes: tuple[str, ...] = ()
    tools = _tool_client(llm) if actor_id is not None and conversation_id else None
    if tools is not None:
        try:
            turn = run_ticket_tools(
                question,
                actor_id=actor_id,
                conversation_id=conversation_id,
                llm=tools,
                assignee_note=assignee_note,
                history=history,
            )
        except LLMUnavailableError:
            return AskResult(
                retrieval=RetrievalResult(query=question.strip(), chunks=[]),
                answer=None,
                answer_error="llm_unavailable",
            )
        if turn.used_tools:
            empty = RetrievalResult(query=question.strip(), chunks=[])
            if not turn.text:
                return AskResult(
                    retrieval=empty,
                    answer=AssistantAnswer(status="chat", answer=TOOL_NO_REPLY, citations=()),
                    answer_error="malformed_response",
                    proposal=turn.proposal,
                    tool_notes=turn.tool_notes,
                )
            return AskResult(
                retrieval=empty,
                answer=AssistantAnswer(status="chat", answer=turn.text, citations=()),
                answer_error=None,
                proposal=turn.proposal,
                tool_notes=turn.tool_notes,
            )
        # No tool was needed. The model's text (for example, a question about missing ticket
        # details) is kept as a fallback in case the knowledge base has nothing to say.
        tool_text = turn.text
        if tool_text and is_ticket_action(question):
            # A request to act on a ticket is answered by the model, not by the FAQ.
            return AskResult(
                retrieval=RetrievalResult(query=question.strip(), chunks=[]),
                answer=AssistantAnswer(status="chat", answer=tool_text, citations=()),
                answer_error=None,
                tool_notes=turn.tool_notes,
            )

    retrieval = retrieve(question)

    # With no evidence the answer is a fixed abstention and no model is called, so no key is needed.
    needs_model = retrieval.grounded
    if needs_model and llm is None and not settings.gemini_api_key:
        return AskResult(retrieval=retrieval, answer=None, answer_error="llm_not_configured")

    try:
        answer = answer_from_retrieval(question, retrieval, llm=llm, history=history)
    except LLMUnavailableError:
        return AskResult(retrieval=retrieval, answer=None, answer_error="llm_unavailable")
    except MalformedLLMResponseError:
        return AskResult(retrieval=retrieval, answer=None, answer_error="malformed_response")
    # The knowledge base has nothing for this, but the model replied with text: show that text
    # instead of a bare "I don't have an answer". The knowledge-base answer is used whenever it
    # has one, so the model's own text never replaces a grounded answer.
    if answer.status == "insufficient" and tool_text:
        return AskResult(
            retrieval=retrieval,
            answer=AssistantAnswer(status="chat", answer=tool_text, citations=()),
            answer_error=None,
            tool_notes=tool_notes,
        )
    return AskResult(retrieval=retrieval, answer=answer, answer_error=None)
