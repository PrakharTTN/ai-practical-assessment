"""Ticket-level authorization: admin, creator and assignee may access a ticket; others get 404.

Inaccessible tickets deliberately look identical to missing ones (no existence leak).

Uses only the two seeded users. The agent is the non-admin "stranger" for tickets that an
admin creates without assigning to them.
"""

import uuid

from tests.backend.helpers import create_ticket, transition_status


def _user_id(client, headers) -> int:
    response = client.get("/api/auth/me", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["id"]


def _admin_ticket_for_agent(client, admin_headers, agent_headers) -> dict:
    """Admin-created ticket assigned to the agent."""
    ticket = create_ticket(client, admin_headers, title=f"Assigned {uuid.uuid4().hex[:8]}")
    agent_id = _user_id(client, agent_headers)
    response = client.patch(
        f"/api/tickets/{ticket['id']}",
        headers=admin_headers,
        json={"assigned_to_id": agent_id},
    )
    assert response.status_code == 200, response.text
    return response.json()


# --- Strangers are rejected ------------------------------------------------


def test_stranger_cannot_view_ticket(client, admin_headers, agent_headers):
    ticket = create_ticket(client, admin_headers)
    response = client.get(f"/api/tickets/{ticket['id']}", headers=agent_headers)
    assert response.status_code == 404
    assert response.json()["error"] == "not_found"


def test_stranger_cannot_update_ticket(client, admin_headers, agent_headers):
    ticket = create_ticket(client, admin_headers, title="Original title")
    response = client.patch(
        f"/api/tickets/{ticket['id']}",
        headers=agent_headers,
        json={"title": "Hijacked"},
    )
    assert response.status_code == 404
    after = client.get(f"/api/tickets/{ticket['id']}", headers=admin_headers).json()
    assert after["title"] == "Original title"


def test_stranger_cannot_change_status(client, admin_headers, agent_headers):
    ticket = create_ticket(client, admin_headers)
    response = transition_status(client, agent_headers, ticket["id"], "cancelled")
    assert response.status_code == 404
    after = client.get(f"/api/tickets/{ticket['id']}", headers=admin_headers).json()
    assert after["status"] == "open"


def test_stranger_cannot_comment(client, admin_headers, agent_headers):
    ticket = create_ticket(client, admin_headers)
    response = client.post(
        f"/api/tickets/{ticket['id']}/comments",
        headers=agent_headers,
        json={"message": "should not be saved"},
    )
    assert response.status_code == 404
    after = client.get(f"/api/tickets/{ticket['id']}", headers=admin_headers).json()
    assert after["comments"] == []


def test_unauthenticated_cannot_view_ticket(client, admin_headers):
    ticket = create_ticket(client, admin_headers)
    response = client.get(f"/api/tickets/{ticket['id']}")
    assert response.status_code == 401


def test_inaccessible_ticket_is_indistinguishable_from_missing(client, admin_headers, agent_headers):
    """A caller must not be able to tell 'not yours' from 'does not exist'."""
    ticket = create_ticket(client, admin_headers)
    inaccessible = client.get(f"/api/tickets/{ticket['id']}", headers=agent_headers)
    missing = client.get("/api/tickets/999999", headers=agent_headers)

    assert inaccessible.status_code == missing.status_code == 404

    def normalized(response, ticket_id):
        body = response.json()
        return {**body, "message": body["message"].replace(str(ticket_id), "<id>")}

    assert normalized(inaccessible, ticket["id"]) == normalized(missing, 999999)


# --- Allowed actors --------------------------------------------------------


def test_admin_can_access_any_ticket(client, admin_headers, agent_headers):
    ticket = create_ticket(client, agent_headers, title="Agent-owned ticket")
    response = client.get(f"/api/tickets/{ticket['id']}", headers=admin_headers)
    assert response.status_code == 200


def test_creator_can_access_own_ticket(client, agent_headers):
    ticket = create_ticket(client, agent_headers, title="My own ticket")
    assert client.get(f"/api/tickets/{ticket['id']}", headers=agent_headers).status_code == 200
    comment = client.post(
        f"/api/tickets/{ticket['id']}/comments",
        headers=agent_headers,
        json={"message": "creator comment"},
    )
    assert comment.status_code == 201


def test_assignee_can_access_assigned_ticket(client, admin_headers, agent_headers):
    ticket = _admin_ticket_for_agent(client, admin_headers, agent_headers)
    assert client.get(f"/api/tickets/{ticket['id']}", headers=agent_headers).status_code == 200
    comment = client.post(
        f"/api/tickets/{ticket['id']}/comments",
        headers=agent_headers,
        json={"message": "assignee comment"},
    )
    assert comment.status_code == 201
    assert transition_status(client, agent_headers, ticket["id"], "in_progress").status_code == 200


def test_reassigning_away_revokes_access(client, admin_headers, agent_headers):
    ticket = _admin_ticket_for_agent(client, admin_headers, agent_headers)
    admin_id = _user_id(client, admin_headers)
    client.patch(
        f"/api/tickets/{ticket['id']}",
        headers=admin_headers,
        json={"assigned_to_id": admin_id},
    )
    response = client.get(f"/api/tickets/{ticket['id']}", headers=agent_headers)
    assert response.status_code == 404


# --- State machine still applies to authorized actors ----------------------


def test_state_machine_still_enforced_for_creator(client, agent_headers):
    ticket = create_ticket(client, agent_headers)
    response = transition_status(client, agent_headers, ticket["id"], "resolved")
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_status_transition"


# --- List / search only expose visible tickets -----------------------------


def test_list_and_search_exclude_inaccessible_tickets(client, admin_headers, agent_headers):
    marker = f"Visibility-{uuid.uuid4().hex[:8]}"
    hidden = create_ticket(client, admin_headers, title=f"{marker} hidden")
    mine = create_ticket(client, agent_headers, title=f"{marker} mine")

    agent_ids = {
        t["id"]
        for t in client.get(
            "/api/tickets", headers=agent_headers, params={"search": marker}
        ).json()
    }
    assert agent_ids == {mine["id"]}

    admin_ids = {
        t["id"]
        for t in client.get(
            "/api/tickets", headers=admin_headers, params={"search": marker}
        ).json()
    }
    assert admin_ids == {hidden["id"], mine["id"]}
