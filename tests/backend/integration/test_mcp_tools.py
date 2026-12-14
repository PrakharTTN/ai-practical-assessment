"""MCP ticket tools against real Postgres.

The tools read the user and the conversation from the environment, which is how the
parent process passes the authenticated identity. The arguments do not include either.
"""

import uuid

import pytest

from app.mcp import server
from tests.backend.helpers import create_ticket


@pytest.fixture
def actor_env(client, admin_headers, monkeypatch):
    me = client.get("/api/auth/me", headers=admin_headers)
    assert me.status_code == 200
    monkeypatch.setenv("MCP_USER_ID", str(me.json()["id"]))
    monkeypatch.setenv("MCP_CONVERSATION_ID", f"conv-{uuid.uuid4().hex}")
    return me.json()["id"]


def test_registered_tools_are_the_ticket_operations():
    assert set(server.tool_names()) == {
        "search_tickets",
        "get_ticket",
        "create_ticket",
        "update_ticket_status",
        "add_ticket_comment",
        "confirm_action",
        "cancel_action",
    }


def test_create_does_nothing_until_confirmed(client, admin_headers, actor_env):
    title = f"Printer jam {uuid.uuid4().hex[:8]}"
    proposed = server.create_ticket(title, "The printer on floor 2 is jammed.", "P1")
    assert proposed["ok"] is True
    assert proposed["requires_confirmation"] is True
    assert "P1" in proposed["summary"]

    listed = client.get("/api/tickets", headers=admin_headers).json()
    assert all(item["title"] != title for item in listed)

    done = server.confirm_action(proposed["pending_id"])
    assert done["ok"] is True
    assert done["result"]["priority"] == "high"
    assert done["result"]["priority_label"] == "P1"

    again = server.confirm_action(proposed["pending_id"])
    assert again["ok"] is False
    assert again["error"] == "already_resolved"


def test_p1_and_p2_stay_distinct(actor_env):
    first = server.confirm_action(server.create_ticket("Outage", "Site down", "P1")["pending_id"])
    second = server.confirm_action(server.create_ticket("Feature down", "Export fails", "P2")["pending_id"])
    assert first["result"]["priority"] == second["result"]["priority"] == "high"
    assert first["result"]["priority_label"] == "P1"
    assert second["result"]["priority_label"] == "P2"


def test_another_conversation_cannot_confirm(actor_env, monkeypatch):
    proposed = server.create_ticket("Door", "The lobby door sticks.", "P4")
    monkeypatch.setenv("MCP_CONVERSATION_ID", "some-other-conversation")
    refused = server.confirm_action(proposed["pending_id"])
    assert refused["ok"] is False
    assert refused["error"] == "not_found"


def test_another_user_cannot_confirm(client, admin_headers, agent_headers, actor_env, monkeypatch):
    proposed = server.create_ticket("Badge", "A badge reader is offline.", "P3")
    agent = client.get("/api/auth/me", headers=agent_headers).json()
    monkeypatch.setenv("MCP_USER_ID", str(agent["id"]))
    refused = server.confirm_action(proposed["pending_id"])
    assert refused == {"ok": False, "error": "not_found", "message": "Pending action not found"}


def test_cancel_leaves_no_ticket(client, admin_headers, actor_env):
    title = f"Cancelled idea {uuid.uuid4().hex[:8]}"
    proposed = server.create_ticket(title, "Do not create this.", "P4")
    assert server.cancel_action(proposed["pending_id"])["ok"] is True
    listed = client.get("/api/tickets", headers=admin_headers).json()
    assert all(item["title"] != title for item in listed)


def test_search_hides_another_users_ticket(client, admin_headers, agent_headers, monkeypatch):
    title = f"Private {uuid.uuid4().hex[:8]}"
    create_ticket(client, admin_headers, title=title)
    agent = client.get("/api/auth/me", headers=agent_headers).json()
    monkeypatch.setenv("MCP_USER_ID", str(agent["id"]))
    monkeypatch.setenv("MCP_CONVERSATION_ID", "agent-conv")
    found = server.search_tickets(query=title)
    assert found["ok"] is True
    assert found["tickets"] == []


def test_get_inaccessible_ticket_is_not_found(client, admin_headers, agent_headers, monkeypatch):
    ticket = create_ticket(client, admin_headers)
    agent = client.get("/api/auth/me", headers=agent_headers).json()
    monkeypatch.setenv("MCP_USER_ID", str(agent["id"]))
    result = server.get_ticket(ticket["id"])
    assert result["ok"] is False
    assert result["error"] == "not_found"


def test_invalid_status_change_is_rejected_on_confirm(client, admin_headers, actor_env):
    ticket = create_ticket(client, admin_headers)
    proposed = server.update_ticket_status(ticket["id"], "closed")
    assert proposed["ok"] is True
    refused = server.confirm_action(proposed["pending_id"])
    assert refused["ok"] is False
    assert client.get(f"/api/tickets/{ticket['id']}", headers=admin_headers).json()["status"] == "open"


def test_comment_is_saved_only_after_confirm(client, admin_headers, actor_env):
    ticket = create_ticket(client, admin_headers)
    proposed = server.add_ticket_comment(ticket["id"], "Checked the logs.")
    before = client.get(f"/api/tickets/{ticket['id']}", headers=admin_headers).json()
    assert before["comments"] == []
    done = server.confirm_action(proposed["pending_id"])
    assert done["ok"] is True
    after = client.get(f"/api/tickets/{ticket['id']}", headers=admin_headers).json()
    assert after["comments"][0]["message"] == "Checked the logs."


def test_missing_identity_is_refused(monkeypatch):
    monkeypatch.delenv("MCP_USER_ID", raising=False)
    result = server.search_tickets()
    assert result["ok"] is False
    assert result["error"] == "unauthorized"
