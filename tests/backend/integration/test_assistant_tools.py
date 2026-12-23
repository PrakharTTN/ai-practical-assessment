"""The assistant's ticket tools, end to end.

The real MCP stdio server runs for each question, against Postgres. Only the model is replaced: a
scripted stand-in makes the tool calls a real model might make, so no network call is needed.
"""

import uuid

import pytest

from app.config import settings
from app.services.assistant import ask as ask_module
from app.services.assistant import grounded_answer
from app.services.assistant.gemini_client import ToolRunResult
from tests.backend.helpers import create_ticket

URL = "/api/assistant/ask"
NO_EVIDENCE_JSON = '{"status": "insufficient", "answer": "", "citations": []}'


class ScriptedModel:
    """Stands in for Gemini: runs the calls in ``script`` through ``execute``, then replies."""

    def __init__(self, script, final_text=""):
        self.script = script
        self.final_text = final_text
        self.results: list[dict] = []
        self.tool_names: list[str] = []
        self.prompts: list[str] = []

    async def run_with_tools(self, *, system_instruction, prompt, tools, execute, max_steps):
        self.prompts.append(prompt)
        self.tool_names = [tool.name for tool in tools]
        for name, args in self.script:
            self.results.append(await execute(name, args))
        return ToolRunResult(text=self.final_text, tool_calls=len(self.script))


class NoKnowledgeBaseModel:
    """Answers the knowledge-base question with no evidence, so the test sees the fallback ran."""

    def generate(self, *, system_instruction, prompt, response_schema):
        return NO_EVIDENCE_JSON


@pytest.fixture
def model_with(monkeypatch):
    """Install a scripted model for the tool path. The knowledge-base path gets a no-evidence fake."""
    monkeypatch.setattr(settings, "gemini_api_key", "test-key-not-real")
    monkeypatch.setattr(grounded_answer, "get_default_client", lambda: NoKnowledgeBaseModel())

    def install(model):
        monkeypatch.setattr(ask_module, "get_default_client", lambda: model)
        return model

    return install


def ask(client, headers, question, conversation):
    return client.post(URL, json={"question": question, "conversation_id": conversation}, headers=headers)


def decide(client, headers, pending_id, conversation, decision):
    return client.post(
        f"/api/assistant/actions/{pending_id}",
        json={"conversation_id": conversation, "decision": decision},
        headers=headers,
    )


def titles(client, headers):
    return [item["title"] for item in client.get("/api/tickets", headers=headers).json()]


def test_a_ticket_question_runs_the_search_as_the_signed_in_user(client, admin_headers, model_with):
    title = f"Open {uuid.uuid4().hex[:8]}"
    create_ticket(client, admin_headers, title=title)
    model = model_with(ScriptedModel([("search_tickets", {"status": "open"})], "You have 1 open ticket."))

    body = ask(client, admin_headers, "What all my tickets are open", str(uuid.uuid4())).json()

    assert body["answer"]["status"] == "chat"
    assert body["answer"]["answer"] == "You have 1 open ticket."
    assert body["answer_error"] is None
    assert any(item["title"] == title for item in model.results[0]["tickets"])


def test_the_model_only_sees_tickets_the_user_may_access(client, admin_headers, agent_headers, model_with):
    title = f"Admin only {uuid.uuid4().hex[:8]}"
    create_ticket(client, admin_headers, title=title)
    model = model_with(ScriptedModel([("search_tickets", {"query": title})]))

    ask(client, agent_headers, "what tickets did I create", str(uuid.uuid4()))

    assert model.results[0]["tickets"] == []


def test_the_model_is_not_offered_confirm_or_cancel(client, admin_headers, model_with):
    model = model_with(ScriptedModel([("search_tickets", {})], "You can see some tickets."))
    ask(client, admin_headers, "anything about my tickets", str(uuid.uuid4()))
    assert "confirm_action" not in model.tool_names
    assert "cancel_action" not in model.tool_names
    assert "create_ticket" in model.tool_names


def test_a_change_is_proposed_and_saved_only_after_the_user_confirms(client, admin_headers, model_with):
    title = f"Printer {uuid.uuid4().hex[:8]}"
    conversation = str(uuid.uuid4())
    model_with(
        ScriptedModel(
            [("create_ticket", {"title": title, "description": "Jammed.", "priority_label": "P2"})],
            "I've prepared the ticket. Confirm to create it.",
        )
    )

    body = ask(client, admin_headers, "create a ticket for the jammed printer", conversation).json()

    assert body["proposal"]["summary"].startswith(f'Create ticket "{title}"')
    assert title not in titles(client, admin_headers)

    done = decide(client, admin_headers, body["proposal"]["pending_id"], conversation, "confirm")
    assert done.status_code == 200, done.text
    assert done.json()["message"].startswith("Created ticket ")
    assert title in titles(client, admin_headers)


def test_a_cancelled_proposal_changes_nothing(client, admin_headers, model_with):
    title = f"Dropped {uuid.uuid4().hex[:8]}"
    conversation = str(uuid.uuid4())
    model_with(ScriptedModel([("create_ticket", {"title": title, "description": "x", "priority_label": "P4"})]))

    body = ask(client, admin_headers, "make a ticket", conversation).json()
    done = decide(client, admin_headers, body["proposal"]["pending_id"], conversation, "cancel")

    assert done.status_code == 200
    assert done.json()["message"] == "Cancelled. Nothing was changed."
    assert title not in titles(client, admin_headers)


def test_the_model_cannot_confirm_its_own_proposal(client, admin_headers, model_with):
    title = f"Self {uuid.uuid4().hex[:8]}"
    model = model_with(
        ScriptedModel(
            [
                ("create_ticket", {"title": title, "description": "x", "priority_label": "P3"}),
                ("confirm_action", {"pending_id": "anything"}),
            ]
        )
    )

    body = ask(client, admin_headers, "make a ticket and confirm it", str(uuid.uuid4())).json()

    assert model.results[1]["error"] == "tool_not_allowed"
    assert body["proposal"] is not None
    assert title not in titles(client, admin_headers)


def test_another_conversation_cannot_confirm_a_proposal(client, admin_headers, model_with):
    title = f"Elsewhere {uuid.uuid4().hex[:8]}"
    conversation = str(uuid.uuid4())
    model_with(ScriptedModel([("create_ticket", {"title": title, "description": "x", "priority_label": "P3"})]))
    body = ask(client, admin_headers, "make a ticket", conversation).json()

    refused = decide(client, admin_headers, body["proposal"]["pending_id"], str(uuid.uuid4()), "confirm")

    assert refused.status_code == 404
    assert title not in titles(client, admin_headers)


def test_the_models_reply_is_shown_when_the_knowledge_base_has_nothing(client, admin_headers, kb_index, model_with):
    reply = "To create a ticket I need a title, a description, and a priority of P1 to P4."
    model = model_with(ScriptedModel([], reply))

    body = ask(client, admin_headers, "can you create a new ticket", str(uuid.uuid4())).json()

    assert model.results == []
    assert body["answer"]["answer"] == reply
    assert body["answer"]["status"] == "chat"


def test_a_request_to_create_a_ticket_is_not_answered_from_the_faq(client, admin_headers, kb_index, model_with):
    reply = "Which priority should it have: P1, P2, P3 or P4?"
    model = model_with(ScriptedModel([], reply))

    body = ask(client, admin_headers, "create a ticket for the printer", str(uuid.uuid4())).json()

    assert model.results == []
    assert body["answer"]["answer"] == reply
    assert body["evidence"] == []


def test_a_question_the_model_does_not_use_tools_for_falls_back_to_the_knowledge_base(
    client, admin_headers, kb_index, model_with
):
    model = model_with(ScriptedModel([], ""))

    body = ask(
        client,
        admin_headers,
        "A user says they can't see their ticket. What should I check?",
        str(uuid.uuid4()),
    ).json()

    assert model.results == []
    assert body["evidence"] != []
    assert body["answer"]["status"] == "insufficient"


def test_a_second_change_in_one_message_is_refused_so_the_first_stays_confirmable(
    client, admin_headers, agent_headers, model_with
):
    ticket = create_ticket(client, admin_headers, title=f"Two changes {uuid.uuid4().hex[:8]}")
    agent = client.get("/api/auth/me", headers=agent_headers).json()
    conversation = str(uuid.uuid4())
    model = model_with(
        ScriptedModel(
            [
                ("update_ticket", {"ticket_id": ticket["id"], "assigned_to_id": agent["id"]}),
                ("update_ticket_status", {"ticket_id": ticket["id"], "status": "in_progress"}),
            ],
            "The assignment is ready to confirm. Moving it to in progress can be done after.",
        )
    )

    body = ask(client, admin_headers, "assign it and start it", conversation).json()

    assert model.results[1]["error"] == "one_change_at_a_time"
    assert body["proposal"]["summary"] == f"Update ticket {ticket['id']}: assignee {agent['name']} ({agent['email']})"


def test_a_refused_status_change_gets_no_proposal_and_the_models_reply_is_shown(
    client, admin_headers, model_with
):
    ticket = create_ticket(client, admin_headers, title=f"Skip steps {uuid.uuid4().hex[:8]}")
    model = model_with(
        ScriptedModel(
            [("update_ticket_status", {"ticket_id": ticket["id"], "status": "closed"})],
            "It is open, so it has to go in progress and resolved first. Want me to start with in progress?",
        )
    )

    body = ask(client, admin_headers, f"close ticket {ticket['id']}", str(uuid.uuid4())).json()

    assert body["proposal"] is None
    assert model.results[0]["error"] == "invalid_status_transition"
    assert "in progress" in model.results[0]["message"]
    assert body["answer"]["answer"].startswith("It is open, so it has to go in progress")


def test_markdown_marks_are_removed_from_the_models_reply(client, admin_headers, model_with):
    ticket = create_ticket(client, admin_headers, title=f"Plain {uuid.uuid4().hex[:8]}")
    model_with(
        ScriptedModel(
            [("get_ticket", {"ticket_id": ticket["id"]})],
            f'Ticket {ticket["id"]} ("Plain") is currently **open** with `low` priority.',
        )
    )

    body = ask(client, admin_headers, f"status of ticket {ticket['id']}", str(uuid.uuid4())).json()

    assert body["answer"]["answer"] == f'Ticket {ticket["id"]} ("Plain") is currently open with low priority.'


def test_a_follow_up_question_sees_the_ticket_from_the_previous_turn(client, admin_headers, model_with):
    ticket_id = create_ticket(client, admin_headers, title=f"Follow {uuid.uuid4().hex[:8]}")["id"]
    conversation = str(uuid.uuid4())
    model = model_with(ScriptedModel([("get_ticket", {"ticket_id": ticket_id})], f"Ticket {ticket_id} is open."))
    ask(client, admin_headers, f"What is the status of ticket {ticket_id}?", conversation)

    model.script = [("get_ticket", {"ticket_id": ticket_id})]
    model.final_text = "It is not assigned to anyone."
    body = ask(client, admin_headers, "who is it assigned to?", conversation).json()

    follow_up = model.prompts[-1]
    assert "<conversation>" in follow_up
    assert f"Ticket {ticket_id} is open." in follow_up
    assert "get_ticket" in follow_up and str(ticket_id) in follow_up
    assert "who is it assigned to?" in follow_up
    assert body["answer"]["answer"] == "It is not assigned to anyone."


def test_another_user_cannot_see_a_conversation_by_its_id(client, admin_headers, agent_headers, model_with):
    ticket_id = create_ticket(client, admin_headers, title=f"Private {uuid.uuid4().hex[:8]}")["id"]
    conversation = str(uuid.uuid4())
    model = model_with(ScriptedModel([("get_ticket", {"ticket_id": ticket_id})], f"Ticket {ticket_id} is open."))
    ask(client, admin_headers, f"status of ticket {ticket_id}", conversation)

    ask(client, agent_headers, "who is it assigned to?", conversation)

    assert "<conversation>" not in model.prompts[-1]
    assert f"Ticket {ticket_id} is open." not in model.prompts[-1]


def test_a_confirmed_change_is_remembered_for_follow_up_questions(client, admin_headers, model_with):
    title = f"Remembered {uuid.uuid4().hex[:8]}"
    conversation = str(uuid.uuid4())
    model = model_with(
        ScriptedModel(
            [("create_ticket", {"title": title, "description": "Noted.", "priority_label": "P3"})],
            "I've prepared the ticket. Confirm to create it.",
        )
    )
    body = ask(client, admin_headers, "create a ticket called " + title, conversation).json()
    done = decide(client, admin_headers, body["proposal"]["pending_id"], conversation, "confirm")
    assert done.status_code == 200, done.text
    model.script = [("search_tickets", {"query": title})]
    model.final_text = "Its priority is P3."

    ask(client, admin_headers, "what priority is it?", conversation)

    assert "[confirm the proposed change]" in model.prompts[-1]
    assert done.json()["message"] in model.prompts[-1]
