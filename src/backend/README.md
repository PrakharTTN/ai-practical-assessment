# Backend

FastAPI application with SQLAlchemy, Alembic, and JWT authentication.

## Layout

```
app/
  main.py              # App entry, CORS, error handlers, health routes
  config.py            # Pydantic settings (DATABASE_URL, JWT, CORS)
  database.py          # SQLAlchemy engine and session
  deps.py              # get_current_user, require_admin
  exceptions.py        # AppError unified error type
  seed.py              # Idempotent seed script
  models/              # User, Ticket, Comment, PendingAction + enums
  schemas/             # Pydantic request/response models
  mcp/server.py        # stdio MCP tools; identity comes from the parent process
  services/
    auth.py            # bcrypt + JWT encode/decode
    ticket_service.py  # ticket operations shared by REST and MCP
    ticket_state_machine.py   # Single status enforcement point
    pending_actions.py # proposed writes, applied only after confirmation
    assistant/         # routing, Gemini, grounded answers, tool loop, memory
    rag/               # chunking, embeddings, Chroma, hybrid retrieval
  routers/
    auth.py            # POST /api/auth/login, GET /api/auth/me
    users.py           # GET/POST/PATCH/DELETE /api/users (admin writes)
    tickets.py         # CRUD, status, comments, CSV export
    assistant.py       # POST /api/assistant/ask and /actions/{id}
alembic/               # Migrations (001 initial schema, 002 priority label + pending actions)
```

## Run locally

```bash
cd src/backend
source .venv/bin/activate
export DATABASE_URL=postgresql://ticket_user:changeme@localhost:5432/tickets_db
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- API: http://localhost:8000
- OpenAPI docs: http://localhost:8000/docs
- Health: http://localhost:8000/api/health

## Database

```bash
export DATABASE_URL=postgresql://ticket_user:changeme@localhost:5432/tickets_db
alembic upgrade head
python -m app.seed
```

Default admin on first seed: `admin@admin.com` / `admin` — see [database/seed-data/README.md](../../database/seed-data/README.md).

Full setup: [database/setup-notes.md](../../database/setup-notes.md).

## Tests

From repo root: `pytest tests/backend -v` (256 tests). See [tests/README.md](../../tests/README.md).

The assistant needs `GEMINI_API_KEY` in the environment. Without it, ticket tools and grounded answers report that the model is not configured. Build the knowledge index with `python -m app.services.rag.ingest`. The MCP server is not started on its own: the assistant starts `python -m app.mcp.server` per question.
