"""One question in, retrieved evidence and (when a model is configured) a validated answer out.

Retrieval always runs, so evidence can be inspected even before a Gemini key is set up. The
answer is separate: if the model is not configured, unreachable, or returns something unusable,
``answer`` is None and ``answer_error`` says which, instead of failing the whole request.
"""

from dataclasses import dataclass
from typing import Literal

from app.config import settings
from app.services.assistant.gemini_client import LLMClient, LLMUnavailableError
from app.services.assistant.grounded_answer import (
    AssistantAnswer,
    MalformedLLMResponseError,
    answer_from_retrieval,
    small_talk_reply,
)
from app.services.rag.retriever import RetrievalResult, retrieve

AnswerError = Literal["llm_not_configured", "llm_unavailable", "malformed_response"]


@dataclass(frozen=True)
class AskResult:
    retrieval: RetrievalResult
    answer: AssistantAnswer | None
    answer_error: AnswerError | None


def ask(question: str, *, llm: LLMClient | None = None) -> AskResult:
    # Greetings are not searches. Skip retrieval so a "Hi" cannot surface documents.
    spoken = small_talk_reply(question)
    if spoken is not None:
        return AskResult(
            retrieval=RetrievalResult(query=question.strip(), chunks=[]),
            answer=AssistantAnswer(status="chat", answer=spoken, citations=()),
            answer_error=None,
        )

    retrieval = retrieve(question)

    # With no evidence the answer is a fixed abstention and no model is called, so no key is needed.
    needs_model = retrieval.grounded
    if needs_model and llm is None and not settings.gemini_api_key:
        return AskResult(retrieval=retrieval, answer=None, answer_error="llm_not_configured")

    try:
        answer = answer_from_retrieval(question, retrieval, llm=llm)
    except LLMUnavailableError:
        return AskResult(retrieval=retrieval, answer=None, answer_error="llm_unavailable")
    except MalformedLLMResponseError:
        return AskResult(retrieval=retrieval, answer=None, answer_error="malformed_response")
    return AskResult(retrieval=retrieval, answer=answer, answer_error=None)
