"""MCP ticket tools against real Postgres.

The tools read the user and the conversation from the environment, which is how the
parent process passes the authenticated identity. The arguments do not include either.
"""

import uuid

import pytest

from app.mcp import server
from app.services import pending_actions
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
        "list_users",
        "create_ticket",
        "update_ticket",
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


def test_invalid_status_change_is_refused_when_proposed_and_explained(client, admin_headers, actor_env):
    ticket = create_ticket(client, admin_headers)

    refused = server.update_ticket_status(ticket["id"], "closed")

    assert refused["ok"] is False
    assert refused["error"] == "invalid_status_transition"
    assert "pending_id" not in refused
    # Says what the ticket can do instead, in plain words.
    assert refused["message"] == (
        "A ticket that is open can't go straight to closed. "
        "It moves one step at a time: open → in progress → resolved → closed. "
        "The next step from open is cancelled or in progress."
    )
    assert client.get(f"/api/tickets/{ticket['id']}", headers=admin_headers).json()["status"] == "open"


def test_a_status_change_that_became_invalid_is_explained_on_confirm(client, admin_headers, actor_env):
    ticket = create_ticket(client, admin_headers)
    proposed = server.update_ticket_status(ticket["id"], "in_progress")
    assert proposed["ok"] is True
    assert proposed["summary"] == f"Change ticket {ticket['id']} to in progress"
    cancelled = client.patch(
        f"/api/tickets/{ticket['id']}/status", headers=admin_headers, json={"status": "cancelled"}
    )
    assert cancelled.status_code == 200

    refused = server.confirm_action(proposed["pending_id"])

    assert refused["ok"] is False
    assert refused["error"] == "invalid_status_transition"
    assert refused["message"] == "The ticket is cancelled, which is final, so it can't be changed to in progress."


def test_a_valid_status_change_is_proposed_and_described_in_plain_words(client, admin_headers, actor_env):
    ticket = create_ticket(client, admin_headers)
    done = server.confirm_action(server.update_ticket_status(ticket["id"], "in_progress")["pending_id"])
    assert done["ok"] is True
    assert pending_actions.describe(done["action"], done["result"]) == f"Ticket {ticket['id']} is now in progress."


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


def test_update_changes_nothing_until_confirmed(client, admin_headers, actor_env):
    ticket = create_ticket(client, admin_headers, title=f"Old {uuid.uuid4().hex[:8]}")
    proposed = server.update_ticket(ticket["id"], title="New title")
    assert proposed["ok"] is True
    assert "title: New title" in proposed["summary"]

    before = client.get(f"/api/tickets/{ticket['id']}", headers=admin_headers).json()
    assert before["title"] == ticket["title"]

    done = server.confirm_action(proposed["pending_id"])
    assert done["ok"] is True
    after = client.get(f"/api/tickets/{ticket['id']}", headers=admin_headers).json()
    assert after["title"] == "New title"


def test_update_priority_label_sets_priority_and_label(client, admin_headers, actor_env):
    ticket = create_ticket(client, admin_headers)
    done = server.confirm_action(server.update_ticket(ticket["id"], priority_label="P4")["pending_id"])
    assert done["ok"] is True
    assert done["result"]["priority"] == "low"
    assert done["result"]["priority_label"] == "P4"
    after = client.get(f"/api/tickets/{ticket['id']}", headers=admin_headers).json()
    assert after["priority"] == "low"
    assert after["priority_label"] == "P4"


def test_update_assignee_then_unassign(client, admin_headers, agent_headers, actor_env):
    ticket = create_ticket(client, admin_headers)
    agent_id = client.get("/api/auth/me", headers=agent_headers).json()["id"]

    assigned = server.confirm_action(server.update_ticket(ticket["id"], assigned_to_id=agent_id)["pending_id"])
    assert assigned["ok"] is True
    after = client.get(f"/api/tickets/{ticket['id']}", headers=admin_headers).json()
    assert after["assigned_to"]["id"] == agent_id

    cleared = server.confirm_action(server.update_ticket(ticket["id"], unassign=True)["pending_id"])
    assert cleared["ok"] is True
    after = client.get(f"/api/tickets/{ticket['id']}", headers=admin_headers).json()
    assert after["assigned_to"] is None


def test_update_to_unknown_user_is_refused_when_proposed(client, admin_headers, actor_env):
    ticket = create_ticket(client, admin_headers)
    refused = server.update_ticket(ticket["id"], assigned_to_id=999999)
    assert refused["ok"] is False
    assert refused["error"] == "not_found"
    assert "pending_id" not in refused


def test_assignee_change_names_the_person_and_not_the_user_id(client, admin_headers, agent_headers, actor_env):
    ticket = create_ticket(client, admin_headers)
    agent = client.get("/api/auth/me", headers=agent_headers).json()

    proposed = server.update_ticket(ticket["id"], assigned_to_id=agent["id"])

    assert proposed["ok"] is True
    assert proposed["summary"] == f"Update ticket {ticket['id']}: assignee {agent['name']} ({agent['email']})"
    assert f"user {agent['id']}" not in proposed["summary"]


def test_update_rejects_bad_input_when_proposed(client, admin_headers, actor_env):
    ticket = create_ticket(client, admin_headers)
    empty_title = server.update_ticket(ticket["id"], title="")
    assert empty_title["ok"] is False
    assert empty_title["error"] == "validation_error"

    nothing = server.update_ticket(ticket["id"])
    assert nothing["error"] == "validation_error"

    both = server.update_ticket(ticket["id"], assigned_to_id=2, unassign=True)
    assert both["error"] == "validation_error"

    bad_label = server.update_ticket(ticket["id"], priority_label="P9")
    assert bad_label["error"] == "validation_error"


def test_update_hidden_ticket_is_not_found(client, admin_headers, agent_headers, monkeypatch):
    ticket = create_ticket(client, admin_headers)
    agent = client.get("/api/auth/me", headers=agent_headers).json()
    monkeypatch.setenv("MCP_USER_ID", str(agent["id"]))
    monkeypatch.setenv("MCP_CONVERSATION_ID", "agent-conv")
    result = server.update_ticket(ticket["id"], title="Hijack")
    assert result["ok"] is False
    assert result["error"] == "not_found"


def test_list_users_returns_no_password_data(client, admin_headers, actor_env):
    result = server.list_users()
    assert result["ok"] is True
    emails = {user["email"] for user in result["users"]}
    assert "agent@example.com" in emails
    for user in result["users"]:
        assert set(user) == {"id", "name", "email", "role"}


def _create_user(client, headers, name: str, email: str) -> dict:
    response = client.post(
        "/api/users",
        headers=headers,
        json={"name": name, "email": email, "password": "secure1", "role": "agent"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_list_users_matches_name_and_email(client, admin_headers, actor_env):
    token = uuid.uuid4().hex[:8]
    adams = _create_user(client, admin_headers, f"John {token}", f"{token}.adams@example.com")
    baker = _create_user(client, admin_headers, f"John {token}", f"{token}.baker@example.com")
    carter = _create_user(client, admin_headers, f"John {token}", f"{token}.carter@example.com")
    _create_user(client, admin_headers, f"Jane {token}", f"{token}.jane@example.com")
    by_email = _create_user(client, admin_headers, f"Pat {token}", f"john.{token}@example.com")

    found = server.list_users(query=f"John {token}")
    assert found["ok"] is True
    assert {user["id"] for user in found["users"]} == {adams["id"], baker["id"], carter["id"]}
    assert all("@" in user["email"] for user in found["users"])

    by_address = server.list_users(query=f"john.{token}@")
    assert [user["id"] for user in by_address["users"]] == [by_email["id"]]

    # A wildcard character is literal, so it does not return every user.
    assert server.list_users(query="_")["users"] == []


def test_create_assigns_the_chosen_user(client, admin_headers, agent_headers, actor_env):
    agent = client.get("/api/auth/me", headers=agent_headers).json()
    title = f"Assigned {uuid.uuid4().hex[:8]}"
    proposed = server.create_ticket(title, "Needs an owner.", "P3", assigned_to_id=agent["id"])
    assert proposed["ok"] is True
    assert agent["email"] in proposed["summary"]

    listed = client.get("/api/tickets", headers=admin_headers).json()
    assert all(item["title"] != title for item in listed)

    done = server.confirm_action(proposed["pending_id"])
    assert done["ok"] is True
    assert done["result"]["assigned_to_id"] == agent["id"]
    saved = client.get(f"/api/tickets/{done['result']['ticket_id']}", headers=admin_headers).json()
    assert saved["assigned_to"]["email"] == agent["email"]


def test_create_unknown_assignee_is_refused(actor_env):
    refused = server.create_ticket("Nobody", "No such person.", "P4", assigned_to_id=999999)
    assert refused["ok"] is False
    assert refused["error"] == "not_found"


def test_search_filters_by_priority(client, admin_headers, actor_env):
    title = f"Low priority {uuid.uuid4().hex[:8]}"
    create_ticket(client, admin_headers, title=title, priority="low")
    in_low = server.search_tickets(query=title, priority="low")
    assert [t["title"] for t in in_low["tickets"]] == [title]
    in_high = server.search_tickets(query=title, priority="high")
    assert in_high["tickets"] == []
    bad = server.search_tickets(priority="urgent")
    assert bad["error"] == "validation_error"
