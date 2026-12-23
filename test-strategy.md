# Test Strategy

## Test Scope

Integration tests against **real PostgreSQL** via FastAPI `TestClient`. No SQLite, no mocked database layer.

| Layer | Location | Status |
|-------|----------|--------|
| Smoke | `tests/backend/test_health.py` | Done |
| Auth | `tests/backend/integration/test_api_auth.py` | Done |
| Tickets CRUD + filter | `tests/backend/integration/test_api_tickets.py` | Done |
| CSV export | `tests/backend/integration/test_api_export.py` | Done |
| State machine | `tests/backend/integration/test_ticket_status_transitions.py` | Done |
| User management | `tests/backend/integration/test_api_users.py` | Done, including delete |
| Ticket access | `tests/backend/integration/test_ticket_authorization.py` | Done |
| Knowledge base | `tests/backend/unit/test_rag_*.py`, `tests/backend/integration/test_rag_*.py` | Done |
| Grounded answers | `tests/backend/unit/test_grounded_answer.py`, `tests/backend/integration/test_grounded_answer.py` | Done, with a fake model |
| Assistant tools | `tests/backend/integration/test_mcp_tools.py`, `test_assistant_tools.py`, `test_assistant_api.py` | Done, with a scripted model and a real MCP process |
| Frontend component | `src/frontend/src/**/*.test.ts(x)` (Vitest + RTL), including the chat panel | Done |

## Unit Tests

State machine logic is covered via API integration tests (hits `ticket_state_machine.py` through `PATCH /api/tickets/{id}/status`). `tests/backend/unit/test_transition_explanation.py` checks the plain-words refusal the assistant shows. The assistant, retrieval, and Gemini client have their own unit tests and never call the network.

## Component Tests

Run: `cd src/frontend && npm test`

- [x] `getAllowedTransitions` mirrors backend state machine
- [x] `getFieldErrors` maps API validation details
- [x] JWT token sessionStorage helpers
- [x] `ProtectedRoute` redirects unauthenticated users; respects loading state
- [x] `ErrorBanner` shows/hides alert message

## API / Integration Tests

Run: `pytest tests/backend -v` (requires PostgreSQL on port 5432)

### State Machine Tests

- [x] Valid transition: Open → In Progress
- [x] Valid transition: Open → Cancelled
- [x] Valid transition: In Progress → Resolved
- [x] Valid transition: In Progress → Cancelled
- [x] Valid transition: Resolved → Closed
- [x] Invalid transitions rejected with `invalid_status_transition`

### User Management Tests

- [x] Admin can create user; new user can log in
- [x] Admin can update user fields and password
- [x] Agent forbidden from create, update, and delete (403)
- [x] Admin can delete a user who has not created a ticket or a comment
- [x] Delete is refused for the caller's own account and for a user who created a ticket (409)
- [x] Duplicate email on create/update (409)
- [x] `GET /api/auth/me` returns profile for session restore

## Edge Case Tests

- [x] Missing title on create → 422
- [x] Empty comment → 422
- [x] Unauthenticated access → 401
- [x] Invalid JWT → 401
- [x] Ticket not found → 404
- [x] CSV export scoped to `created_by`
- [x] Same-status transition rejected

## Manual Verification

- [x] Full Docker stack (`docker compose up --build`)
- [x] Browser walkthrough: login, tickets, export, team management, and the chat panel
- [x] User-confirmed: create, edit, and delete users; the assistant's ticket tools and follow-up questions

## Tests Not Covered (and why)

| Area | Reason |
|------|--------|
| E2E browser automation | Out of scope; manual + component tests sufficient |
| Load/performance | Out of assessment scope |
| Role-based ticket write restrictions | Not required; all authenticated users can edit tickets |
| Ticket/comment delete | Out of scope. User delete is implemented and tested |
| Concurrent status updates | Documented edge case; no optimistic locking in Core |
| Live Gemini evaluation set | The 40-question set has not been scored against the real model. Tests use a fake |
