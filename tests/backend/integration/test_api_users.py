"""User management API tests."""

import uuid


def test_list_users_requires_auth(client):
    response = client.get("/api/users")
    assert response.status_code == 401


def test_list_users_as_admin(client, admin_headers):
    response = client.get("/api/users", headers=admin_headers)
    assert response.status_code == 200
    data = response.json()
    assert len(data) >= 2
    assert all("email" in u and "password" not in str(u) for u in data)


def test_get_me_returns_current_user(client, admin_headers):
    response = client.get("/api/auth/me", headers=admin_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["email"] == "admin@admin.com"
    assert data["role"] == "admin"


def test_get_me_requires_auth(client):
    response = client.get("/api/auth/me")
    assert response.status_code == 401


def test_admin_can_create_user(client, admin_headers):
    email = f"support-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/users",
        headers=admin_headers,
        json={
            "name": "New Support Agent",
            "email": email,
            "password": "secure1",
            "role": "agent",
        },
    )
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["email"] == email
    assert data["role"] == "agent"
    assert "password" not in data

    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "secure1"},
    )
    assert login.status_code == 200


def test_agent_cannot_create_user(client, agent_headers):
    response = client.post(
        "/api/users",
        headers=agent_headers,
        json={
            "name": "Blocked User",
            "email": f"blocked-{uuid.uuid4().hex[:8]}@example.com",
            "password": "secure1",
            "role": "agent",
        },
    )
    assert response.status_code == 403
    assert response.json()["error"] == "forbidden"


def test_create_user_duplicate_email(client, admin_headers):
    response = client.post(
        "/api/users",
        headers=admin_headers,
        json={
            "name": "Duplicate",
            "email": "admin@admin.com",
            "password": "secure1",
            "role": "agent",
        },
    )
    assert response.status_code == 409
    assert response.json()["error"] == "duplicate_email"


def test_create_user_validation(client, admin_headers):
    response = client.post(
        "/api/users",
        headers=admin_headers,
        json={
            "name": "",
            "email": "not-an-email",
            "password": "x",
            "role": "agent",
        },
    )
    assert response.status_code == 422


def test_admin_can_update_user(client, admin_headers):
    email = f"edit-{uuid.uuid4().hex[:8]}@example.com"
    create = client.post(
        "/api/users",
        headers=admin_headers,
        json={
            "name": "Before Edit",
            "email": email,
            "password": "secure1",
            "role": "agent",
        },
    )
    user_id = create.json()["id"]

    response = client.patch(
        f"/api/users/{user_id}",
        headers=admin_headers,
        json={
            "name": "After Edit",
            "role": "admin",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["name"] == "After Edit"
    assert data["role"] == "admin"
    assert data["email"] == email


def test_admin_can_update_user_password(client, admin_headers):
    email = f"pwd-{uuid.uuid4().hex[:8]}@example.com"
    create = client.post(
        "/api/users",
        headers=admin_headers,
        json={
            "name": "Password User",
            "email": email,
            "password": "oldpass1",
            "role": "agent",
        },
    )
    user_id = create.json()["id"]

    response = client.patch(
        f"/api/users/{user_id}",
        headers=admin_headers,
        json={"password": "newpass1"},
    )
    assert response.status_code == 200

    old_login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "oldpass1"},
    )
    assert old_login.status_code == 401

    new_login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "newpass1"},
    )
    assert new_login.status_code == 200


def test_agent_cannot_update_user(client, agent_headers, admin_headers):
    users = client.get("/api/users", headers=admin_headers).json()
    target_id = users[0]["id"]

    response = client.patch(
        f"/api/users/{target_id}",
        headers=agent_headers,
        json={"name": "Blocked Edit"},
    )
    assert response.status_code == 403


def test_update_user_not_found(client, admin_headers):
    response = client.patch(
        "/api/users/999999",
        headers=admin_headers,
        json={"name": "Missing"},
    )
    assert response.status_code == 404


def _create_agent(client, admin_headers, name: str) -> dict:
    email = f"{name}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/users",
        headers=admin_headers,
        json={"name": name, "email": email, "password": "secure1", "role": "agent"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_admin_can_delete_a_user(client, admin_headers):
    user = _create_agent(client, admin_headers, "Removable")

    response = client.delete(f"/api/users/{user['id']}", headers=admin_headers)

    assert response.status_code == 204
    assert response.content == b""
    listed = client.get("/api/users", headers=admin_headers).json()
    assert user["id"] not in {item["id"] for item in listed}
    login = client.post("/api/auth/login", json={"email": user["email"], "password": "secure1"})
    assert login.status_code == 401


def test_deleting_an_assignee_leaves_the_ticket_unassigned(client, admin_headers):
    user = _create_agent(client, admin_headers, "Assignee")
    created = client.post(
        "/api/tickets",
        headers=admin_headers,
        json={
            "title": f"Assigned {uuid.uuid4().hex[:8]}",
            "description": "Still here after the assignee is removed.",
            "priority": "low",
            "assigned_to_id": user["id"],
        },
    )
    assert created.status_code == 201, created.text
    ticket_id = created.json()["id"]

    response = client.delete(f"/api/users/{user['id']}", headers=admin_headers)

    assert response.status_code == 204
    ticket = client.get(f"/api/tickets/{ticket_id}", headers=admin_headers).json()
    assert ticket["assigned_to"] is None


def test_a_user_who_created_a_ticket_cannot_be_deleted(client, admin_headers):
    user = _create_agent(client, admin_headers, "Author")
    login = client.post("/api/auth/login", json={"email": user["email"], "password": "secure1"})
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    ticket = client.post(
        "/api/tickets",
        headers=headers,
        json={"title": "Mine", "description": "Created by the user.", "priority": "low"},
    )
    assert ticket.status_code == 201, ticket.text

    response = client.delete(f"/api/users/{user['id']}", headers=admin_headers)

    assert response.status_code == 409
    assert response.json()["error"] == "user_in_use"
    still_there = client.get("/api/users", headers=admin_headers).json()
    assert user["id"] in {item["id"] for item in still_there}


def test_admin_cannot_delete_their_own_account(client, admin_headers):
    me = client.get("/api/auth/me", headers=admin_headers).json()

    response = client.delete(f"/api/users/{me['id']}", headers=admin_headers)

    assert response.status_code == 409
    assert response.json()["error"] == "cannot_delete_self"


def test_agent_cannot_delete_a_user(client, admin_headers, agent_headers):
    user = _create_agent(client, admin_headers, "Protected")

    response = client.delete(f"/api/users/{user['id']}", headers=agent_headers)

    assert response.status_code == 403
    assert response.json()["error"] == "forbidden"


def test_delete_user_requires_auth(client, admin_headers):
    user = _create_agent(client, admin_headers, "Guarded")

    response = client.delete(f"/api/users/{user['id']}")

    assert response.status_code == 401


def test_delete_missing_user(client, admin_headers):
    response = client.delete("/api/users/999999", headers=admin_headers)
    assert response.status_code == 404


def test_update_user_duplicate_email(client, admin_headers):
    users = client.get("/api/users", headers=admin_headers).json()
    agent = next(u for u in users if u["email"] == "agent@example.com")

    response = client.patch(
        f"/api/users/{agent['id']}",
        headers=admin_headers,
        json={"email": "admin@admin.com"},
    )
    assert response.status_code == 409
    assert response.json()["error"] == "duplicate_email"
