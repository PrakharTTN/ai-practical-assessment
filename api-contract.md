# API Contract

All protected routes require header: `Authorization: Bearer <access_token>`

Error shape: `{ "error": "<code>", "message": "<text>", "details": {} }`

**Ticket access rule (all ticket and comment routes):** a user may access a ticket only if they are an `admin`, the ticket's creator (`created_by`), or its assignee (`assigned_to`). Everyone else receives `404 not_found` (identical to a missing ticket, so ticket existence is not disclosed); list/search results are filtered to accessible tickets. The same rule is enforced for the AI assistant's tools.

---

## Endpoint: Health Check

Method: GET  
Path: `/api/health`  
Purpose: Liveness check for Docker, load balancers, and smoke tests  
Auth: Public

### Response `200`

```json
{
  "status": "ok",
  "service": "ticket-api"
}
```

### Notes

- Root path `GET /health` also returns `{"status": "ok"}` (no `service` field) — legacy/simple probe
- Used by `docker-up-local` skill verification and `tests/backend/test_health.py`

---

## Endpoint: Login

Method: POST  
Path: `/api/auth/login`  
Purpose: Authenticate seeded user and receive JWT  
Auth: Public

### Request

```json
{
  "email": "admin@admin.com",
  "password": "admin"
}
```

### Response `200`

```json
{
  "access_token": "<jwt>",
  "token_type": "bearer"
}
```

### Validation Rules

- `email` — required, valid email format
- `password` — required, non-empty

### Error Responses

- `401 unauthorized` — invalid email or password

---

## Endpoint: Current User

Method: GET  
Path: `/api/auth/me`  
Purpose: Return authenticated user profile (role, name, email)  
Auth: Bearer JWT required

### Response `200`

```json
{
  "id": 1,
  "name": "Admin User",
  "email": "admin@admin.com",
  "role": "admin"
}
```

### Error Responses

- `401 unauthorized`

---

## Endpoint: List Users

Method: GET  
Path: `/api/users`  
Purpose: Return seeded users for assignee dropdown (no passwords)  
Auth: Bearer JWT required

### Response `200`

```json
[
  { "id": 1, "name": "Admin User", "email": "admin@admin.com", "role": "admin" }
]
```

### Error Responses

- `401 unauthorized`

---

## Endpoint: Create User

Method: POST  
Path: `/api/users`  
Purpose: Onboard a new admin or support agent (admin only)  
Auth: Bearer JWT — **admin role required**

### Request

```json
{
  "name": "Jane Smith",
  "email": "jane@company.com",
  "password": "temporary1",
  "role": "agent"
}
```

`role` — `admin` or `agent` (`agent` = support staff in the UI)

### Response `201`

```json
{
  "id": 3,
  "name": "Jane Smith",
  "email": "jane@company.com",
  "role": "agent"
}
```

### Validation Rules

- `name` — required, 1–100 characters
- `email` — required, valid format, unique
- `password` — required, min 6 characters
- `role` — required enum: `admin`, `agent`

### Error Responses

- `401 unauthorized`
- `403 forbidden` — caller is not admin
- `409 duplicate_email` — email already registered
- `422 validation_error` — invalid fields

---

## Endpoint: Update User

Method: PATCH  
Path: `/api/users/{id}`  
Purpose: Update an existing admin or support agent (admin only)  
Auth: Bearer JWT — **admin role required**

### Request

All fields optional; at least one required. Omit `password` to leave it unchanged.

```json
{
  "name": "Jane Smith",
  "email": "jane.smith@company.com",
  "password": "newpassword1",
  "role": "admin"
}
```

### Response `200`

```json
{
  "id": 3,
  "name": "Jane Smith",
  "email": "jane.smith@company.com",
  "role": "admin"
}
```

### Validation Rules

- `name` — optional, 1–100 characters
- `email` — optional, valid format, unique among other users
- `password` — optional, min 6 characters when provided
- `role` — optional enum: `admin`, `agent`

### Error Responses

- `401 unauthorized`
- `403 forbidden` — caller is not admin
- `404 not_found` — user id does not exist
- `409 duplicate_email` — email already registered
- `422 validation_error` — invalid fields or empty body

---

## Endpoint: Delete User

Method: DELETE  
Path: `/api/users/{id}`  
Purpose: Remove an admin or support agent (admin only)  
Auth: Bearer JWT — **admin role required**

### Response `204`

Empty body.

Tickets assigned to the user stay and become unassigned. Pending assistant actions for that user are removed with the account.

### Error Responses

- `401 unauthorized`
- `403 forbidden` — caller is not admin
- `404 not_found` — user id does not exist
- `409 cannot_delete_self` — an admin cannot delete the account they are signed in with
- `409 user_in_use` — the user created a ticket or a comment. Those records keep their author, so the account stays.

---

## Endpoint: List Tickets

Method: GET  
Path: `/api/tickets`  
Purpose: List tickets with optional search/filter  
Auth: Bearer JWT required — returns only tickets the caller can access (admins see all; others see tickets they created or are assigned to)

### Request

Query parameters (all optional):

| Param | Type | Description |
|-------|------|-------------|
| `status` | enum | `open`, `in_progress`, `resolved`, `closed`, `cancelled` |
| `priority` | enum | `low`, `medium`, `high` |
| `search` | string | Case-insensitive substring match on `title` |

### Response `200`

```json
[
  {
    "id": 1,
    "title": "Cannot reset password",
    "description": "...",
    "priority": "high",
    "status": "open",
    "assigned_to": { "id": 2, "name": "Support Agent", "email": "agent@example.com", "role": "agent" },
    "created_by": { "id": 1, "name": "Admin User", "email": "admin@admin.com", "role": "admin" },
    "created_at": "2026-07-10T12:00:00+00:00",
    "updated_at": "2026-07-10T12:00:00+00:00"
  }
]
```

### Error Responses

- `401 unauthorized` — missing or invalid token

---

## Endpoint: Create Ticket

Method: POST  
Path: `/api/tickets`  
Purpose: Create a new support ticket  
Auth: Bearer JWT required

### Request

```json
{
  "title": "Printer not working",
  "description": "Floor 2 printer shows offline",
  "priority": "medium",
  "assigned_to_id": 2
}
```

### Response `201`

Ticket object with `status: "open"`, `created_by` set from JWT (client-supplied `created_by` ignored).

### Validation Rules

- `title` — required, 1–200 chars
- `description` — required, 1–5000 chars
- `priority` — required, one of `low`, `medium`, `high`
- `assigned_to_id` — optional; must reference existing user if provided
- `status` — not accepted on create; always `open`

### Error Responses

- `401 unauthorized`
- `404 not_found` — assignee user does not exist
- `422 validation_error` — missing/invalid fields

---

## Endpoint: Export Tickets (CSV)

Method: GET  
Path: `/api/tickets/export`  
Purpose: Export authenticated user's self-created tickets as CSV  
Auth: Bearer JWT required

### Request

No body. No `userId` override param.

### Response `200`

`Content-Type: text/csv`  
`Content-Disposition: attachment; filename=tickets_export.csv`

Columns: `id`, `title`, `description`, `priority`, `status`, `assigned_to_email`, `created_at`, `updated_at`

Only tickets where `created_by_id` matches the authenticated user.

### Error Responses

- `401 unauthorized`

---

## Endpoint: Get Ticket

Method: GET  
Path: `/api/tickets/{id}`  
Purpose: Retrieve ticket details including comments  
Auth: Bearer JWT required

### Response `200`

```json
{
  "id": 1,
  "title": "...",
  "description": "...",
  "priority": "high",
  "status": "open",
  "assigned_to": null,
  "created_by": { "id": 1, "name": "...", "email": "...", "role": "admin" },
  "created_at": "...",
  "updated_at": "...",
  "comments": [
    {
      "id": 1,
      "message": "...",
      "created_by": { "id": 2, "name": "...", "email": "...", "role": "agent" },
      "created_at": "..."
    }
  ]
}
```

### Error Responses

- `401 unauthorized`
- `404 not_found` — ticket does not exist, or caller is not an admin, the creator or the assignee

---

## Endpoint: Update Ticket

Method: PATCH  
Path: `/api/tickets/{id}`  
Purpose: Update ticket fields (title, description, priority, assignee) — **not status**  
Auth: Bearer JWT required

### Request

```json
{
  "title": "Updated title",
  "priority": "high",
  "assigned_to_id": null
}
```

All fields optional; at least one required.

### Response `200`

Updated ticket object (without comments list populated on patch response — includes comments from detail load).

### Validation Rules

- `status` — **not accepted**; use status endpoint
- `priority_label` — optional, one of `P1`–`P4`; sets `priority` (P1/P2 → `high`, P3 → `medium`, P4 → `low`) and stores the label. A plain `priority` change clears `priority_label`.
- `assigned_to_id` — must reference existing user if not null

### Error Responses

- `401 unauthorized`
- `404 not_found` — ticket or assignee not found, or caller has no access to the ticket
- `422 validation_error` — empty body or invalid fields

---

## Endpoint: Change Ticket Status

Method: PATCH  
Path: `/api/tickets/{id}/status`  
Purpose: Transition ticket status via enforced state machine  
Auth: Bearer JWT required

### Request

```json
{
  "status": "in_progress"
}
```

### Response `200`

Updated ticket object.

### Validation Rules — Allowed transitions

| From | To |
|------|-----|
| `open` | `in_progress`, `cancelled` |
| `in_progress` | `resolved`, `cancelled` |
| `resolved` | `closed` |

Same-status and all other transitions are rejected.

### Error Responses

- `400 invalid_status_transition`:

```json
{
  "error": "invalid_status_transition",
  "message": "Cannot transition from 'open' to 'resolved'",
  "details": {},
  "current_status": "open",
  "requested_status": "resolved"
}
```

- `401 unauthorized`
- `404 not_found` — ticket not found, or caller has no access to the ticket

---

## Endpoint: Add Comment

Method: POST  
Path: `/api/tickets/{id}/comments`  
Purpose: Add a comment to a ticket  
Auth: Bearer JWT required

### Request

```json
{
  "message": "Investigating the issue now."
}
```

### Response `201`

```json
{
  "id": 5,
  "message": "Investigating the issue now.",
  "created_by": { "id": 1, "name": "...", "email": "...", "role": "admin" },
  "created_at": "..."
}
```

`created_by` set from JWT.

### Validation Rules

- `message` — required, 1–5000 chars

### Error Responses

- `401 unauthorized`
- `404 not_found` — ticket does not exist, or caller has no access to the ticket
- `422 validation_error` — empty message

---

## Endpoint: Ask the Knowledge Assistant

`POST /api/assistant/ask` — JWT required (any authenticated user). Answers from the synthetic support knowledge base and does not change tickets. A short name or email (for example `john`, or `assign to john`) is answered from the user directory instead: matching people come back in `choices`, with no knowledge-base search.

### Request

```json
{
  "question": "A user says they can't see their ticket. What should I check?",
  "conversation_id": "7d1c2a0e-6a51-4f0e-9d7b-2f1d0e5c9a10",
  "assignee_id": null
}
```

- `conversation_id` — optional, up to 64 characters. The chat panel sends one id per session. A change proposed in a conversation can only be confirmed with the same id. Without it, a proposal is shown but cannot be confirmed later. The server keeps the last 8 turns of each conversation for the signed-in user (questions, answers, and the ticket lookups behind them) for up to 2 hours, so follow-up questions such as "who is it assigned to?" can refer to earlier turns. This memory is in-process only: it is lost on backend restart and is not shared between server workers.
- `assignee_id` — optional. A person the user picked from the name lookup. It is passed to the model as the assignee for ticket changes that ask for one.

### Response `200`

```json
{
  "question": "A user says they can't see their ticket. What should I check?",
  "retrieval": { "mode": "hybrid", "top_k": 6, "min_score": 0.2 },
  "evidence_found": true,
  "evidence": [
    {
      "chunk_id": "06_troubleshooting.md:1",
      "source": "06_troubleshooting.md",
      "section": "Troubleshooting Guide",
      "text": "**Ticket not visible:** ...",
      "score": 0.5905,
      "keyword_score": 2.59
    }
  ],
  "answer": {
    "status": "grounded",
    "answer": "...",
    "citations": ["06_troubleshooting.md:1"],
    "reason": null
  },
  "answer_error": null,
  "choices": [],
  "proposal": null
}
```

`proposal` is set when the model proposed a change through a ticket tool, as `{ "pending_id", "summary" }`. Nothing has been saved yet: the caller confirms or cancels it with the endpoint below.

- At most one change is proposed per question. A second change in the same question is refused, so the Confirm button always matches what the reply says. The user asks for the next change after confirming or cancelling.
- `summary` names people by name and email, never by user id, and says statuses in words ("in progress").
- A status change is checked against the ticket lifecycle when it is proposed, not when it is confirmed. A change the lifecycle does not allow (for example `open` to `closed`) gets no proposal. The reply explains the allowed steps ("open → in progress → resolved → closed"), and the state machine itself is unchanged. If the ticket changes between proposal and confirmation, the confirm call returns `400 invalid_status_transition` with the same plain-words explanation.
- An unknown assignee is refused when the change is proposed.

`choices` is a list of `{id, name, email, role}` when the question is a name or email lookup, and `[]` otherwise. At most 8 people are returned. The reply asks the caller to choose one; nothing is assigned until a later confirmed action uses the chosen id.

- `evidence` — chunks that passed the dense similarity floor, best first (at most `top_k`). Always returned, even when no model is available.
- `answer.status` — `grounded`, `partial`, `insufficient`, or `chat`. `citations` are chunk ids validated against `evidence`; the backend rejects any answer that cites a chunk that was not retrieved. `chat` is a conversational reply (a greeting, or a list of people to choose from) and has no citations.
- `answer.reason` — set when the model's reply was replaced by a fixed abstention: `no_evidence` (nothing passed the floor, model not called), `invalid_citation`, `no_citations`, `empty_answer`.
- `answer` is `null` and `answer_error` is set when no model answer is available: `llm_not_configured` (no `GEMINI_API_KEY`), `llm_unavailable` (network, quota, timeout), `malformed_response` (reply was not the expected JSON).

### Error Responses

- `401 unauthorized`
- `422 validation_error` — `question` missing, blank, or longer than 1000 characters
- `503 knowledge_base_unavailable` — the index has not been built (`python -m app.services.rag.ingest`)

---

## Endpoint: Confirm or Cancel an Assistant Proposal

Method: POST  
Path: `/api/assistant/actions/{pending_id}`  
Auth: Bearer JWT required. Only the user who made the proposal, in the same conversation, can act on it.

### Request

```json
{ "conversation_id": "7d1c2a0e-6a51-4f0e-9d7b-2f1d0e5c9a10", "decision": "confirm" }
```

`decision` is `confirm` or `cancel`. The model cannot call this endpoint: `confirm_action` and `cancel_action` are not offered to it.

### Response `200`

```json
{ "ok": true, "message": "Created ticket 12 at P2." }
```

### Error Responses

- `401 unauthorized`
- `404 not_found` — no such proposal, or it belongs to another user or conversation
- `409 already_resolved` — already confirmed or cancelled
- `409 expired` — older than 30 minutes; nothing was changed
