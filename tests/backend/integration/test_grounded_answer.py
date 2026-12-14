"""Grounded answers over the real retriever and index, with a fake model.

Real: embeddings, Chroma, hybrid retrieval, the noise floor, prompt assembly, and validation.
Fake: the model. The fake's replies are written from the prompt, so the tests check that the
backend passes the real chunk IDs through and handles the reply correctly. They do not measure
the real model's judgement.
"""

from app.services.assistant.grounded_answer import ABSTAIN_MESSAGE, answer_question
from app.services.rag.retriever import retrieve


class FakeLLM:
    def __init__(self, reply):
        self._reply = reply  # callable(prompt) -> str
        self.prompts: list[str] = []

    def generate(self, *, system_instruction, prompt, response_schema):
        self.prompts.append(prompt)
        return self._reply(prompt)


TICKET_NOT_VISIBLE = "A user says they can't see their ticket. What should I check?"


def test_answerable_question_is_answered_from_the_retrieved_chunk(kb_index):
    retrieved_ids = [c.chunk_id for c in retrieve(TICKET_NOT_VISIBLE).chunks]
    assert "06_troubleshooting.md:1" in retrieved_ids  # precondition: the evidence is retrieved

    def reply(prompt):
        assert "06_troubleshooting.md:1" in prompt  # the real chunk ID reached the model
        return (
            '{"status": "grounded", "answer": "Check account, project membership and filters.", '
            '"citations": ["06_troubleshooting.md:1"]}'
        )

    result = answer_question(TICKET_NOT_VISIBLE, llm=FakeLLM(reply))

    assert result.status == "grounded"
    assert [c.chunk_id for c in result.citations] == ["06_troubleshooting.md:1"]
    assert "Ticket not visible" in result.citations[0].text


def test_off_topic_question_never_reaches_the_model(kb_index):
    llm = FakeLLM(lambda prompt: '{"status": "grounded", "answer": "x", "citations": ["01_ticket_lifecycle.md:0"]}')
    result = answer_question("What is the weather in Paris?", llm=llm)

    assert llm.prompts == []
    assert result.status == "insufficient"
    assert result.answer == ABSTAIN_MESSAGE
    assert result.reason == "no_evidence"


def test_related_question_the_model_cannot_answer_is_abstained(kb_index):
    question = "How do I reset a user's password?"
    assert retrieve(question).grounded  # precondition: related text is retrieved, so the model is called

    llm = FakeLLM(lambda prompt: '{"status": "insufficient", "answer": "", "citations": []}')
    result = answer_question(question, llm=llm)

    assert len(llm.prompts) == 1
    assert result.status == "insufficient"
    assert result.answer == ABSTAIN_MESSAGE


def test_model_citing_a_chunk_it_was_not_given_is_rejected(kb_index):
    llm = FakeLLM(
        lambda prompt: '{"status": "grounded", "answer": "Passwords are reset in the admin panel.", '
        '"citations": ["99_invented.md:0"]}'
    )
    result = answer_question(TICKET_NOT_VISIBLE, llm=llm)

    assert result.status == "insufficient"
    assert result.reason == "invalid_citation"
    assert "admin panel" not in result.answer
