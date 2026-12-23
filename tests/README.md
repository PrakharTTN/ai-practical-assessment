# Tests

Test suites for the Support Ticket Management System.

## Backend (`tests/backend/`)

Integration tests against **real PostgreSQL** — no SQLite, no mocked database.

```
tests/
  backend/
    conftest.py                          # client, admin_headers, agent_headers; no live Gemini
    helpers.py                           # create_ticket, ticket_in_status utilities
    test_health.py                       # GET /api/health smoke test
    integration/
      test_api_auth.py                   # login, 401 cases
      test_api_tickets.py                # CRUD, filter, validation, priority label
      test_api_export.py                 # CSV scoping
      test_api_users.py                  # user management, including delete
      test_ticket_status_transitions.py  # state machine (mandatory)
      test_ticket_authorization.py       # admin, creator, or assignee
      test_mcp_tools.py                  # MCP tools and the confirmation gate
      test_assistant_api.py              # /api/assistant/ask
      test_assistant_tools.py            # tool loop with a scripted model
      test_rag_*.py                      # retrieval and the evaluation set
      test_grounded_answer.py            # citation checks with a fake model
    unit/
      test_grounded_answer.py            # answer statuses and malformed replies
      test_gemini_tool_loop.py           # tool round trip, no live key
      test_conversation_memory.py        # per-user history limits
      test_user_lookup.py                # name and email search
      test_ticket_action_routing.py      # which questions go to the tools
      test_transition_explanation.py     # plain-words refusal of a bad status
      test_rag_*.py                      # chunking and keyword search
  requirements.txt                       # pytest, httpx
```

**Latest run:** 256 passed — see [test-results.md](../test-results.md).

```bash
export DATABASE_URL=postgresql://ticket_user:changeme@localhost:5432/tickets_db
docker compose up -d postgres
pytest tests/backend -v
```

Requires PostgreSQL on port **5432** (Docker `tickets-postgres` or local install).

## Frontend (`src/frontend/`)

Component tests with Vitest + React Testing Library (28 tests).

```bash
cd src/frontend
npm test
```

See [test-strategy.md](../test-strategy.md) for scope and coverage notes.
