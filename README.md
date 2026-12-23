# Support Desk — Support Ticket Management System

Full-stack internal app for creating, assigning, and progressing support tickets through a fixed lifecycle. It includes JWT auth, role-based visibility, CSV export, admin team management, and a **floating AI assistant** that answers how-to questions from a Markdown knowledge base and reads or **proposes** ticket changes on your behalf — writes apply only after you confirm.

```mermaid
flowchart LR
  subgraph client [Browser]
    UI[React SPA]
    Asst[Support assistant]
  end
  subgraph api [FastAPI]
    SM[State machine]
    RAG[Hybrid RAG]
    MCP[MCP ticket tools]
  end
  DB[(PostgreSQL)]
  UI --> api
  Asst --> RAG
  Asst --> MCP
  api --> DB
```

How a question becomes a **response** or **confirmed action**:

```mermaid
flowchart TB
  Q([User question]) --> O[Assistant orchestrator]
  O --> HI{Greeting?}
  HI -->|yes| R1([Response · chat])
  HI -->|no| TP[Gemini tool pass]
  TP -->|MCP used| LIVE[MCP · PostgreSQL]
  LIVE --> R2([Response · live ticket data])
  LIVE --> P{Write proposed?}
  P -->|yes| A[[Confirm or cancel action]]
  A -->|confirmed| R3([Response · change applied])
  A -->|cancelled| R4([Response · cancelled])
  P -->|no| R2
  TP -->|no tools| TA{Ticket action wording?}
  TA -->|yes| R7([Response · model reply, not FAQ])
  TA -->|no| KB[Hybrid RAG · Chroma]
  KB --> R5([Response · KB answer + citations])
  KB -->|weak evidence| R6([Response · abstain or tool fallback])
```

| Layer | Stack |
|-------|--------|
| Frontend | React, Vite, TypeScript |
| Backend | FastAPI, SQLAlchemy, Alembic |
| Data | PostgreSQL; Chroma + local embeddings for the assistant KB |
| Auth | JWT (`sessionStorage`); bcrypt password hashes |
| Assistant | Gemini tool loop → MCP stdio server; RAG with citation checks in code |

**Tests:** **256** backend (pytest + real Postgres) + **28** frontend — see [test-results.md](./test-results.md).

---

## What you can do

| Area | Highlights |
|------|------------|
| **Tickets** | CRUD, comments, search/filter on the list, CSV export of tickets you created |
| **Lifecycle** | Status changes enforced by a backend state machine (not free-form dropdowns) |
| **Access** | Admins see all tickets; others see tickets they created or are assigned to |
| **Team** | Admins manage users at `/users` (create, edit, delete) |
| **Assistant** | Policy/how-to from the KB; live ticket lookup and mutations via tools, with a confirm/cancel gate |

Default sign-in after seed: [database/seed-data/README.md](./database/seed-data/README.md) (`admin@admin.com` / `admin` — documented only, not shown on the login page).

---

## Screenshots

### Sign in

Centered login shell — credentials are documented in seed notes, not on the page.

![Sign in — Support Desk login page](./docs/screenshots/login.png)

### Ticket list and filters

Browse all tickets (role-scoped), export your own tickets as CSV, and narrow the table with search and filters.

![Ticket list — all tickets with nav and export](./docs/screenshots/tickets-list.png)

![Ticket list — search and Apply Filters](./docs/screenshots/tickets-filter.png)

### Ticket detail

Edit fields, change status along allowed transitions, assign users, and add comments.

![Ticket detail — status, assignee, and comments](./docs/screenshots/ticket-detail.png)

### Team management (admin)

Create, edit, and delete users from the Team page.

![Team members — admin user management](./docs/screenshots/team-users.png)

### Support assistant

Floating panel on every authenticated page. It runs as the signed-in user; ticket writes become `pending_actions` until you confirm. Set `GEMINI_API_KEY` in `.env` for grounded KB answers and ticket tools (ingest steps under [Local setup](#local-setup) and [Quick start (Docker)](#quick-start-docker)).

![Support assistant — assignee proposal ready to confirm](./docs/screenshots/Chat1.png)

![Support assistant — confirmed update and knowledge-base lifecycle answer](./docs/screenshots/Chat2.png)

File index: [docs/screenshots/README.md](./docs/screenshots/README.md).

---

## Quick start (Docker)

Local verification only — not a production deployment.

```bash
cp .env.example .env
chmod +x scripts/docker/*.sh
docker compose up --build
```

| Service | URL |
|---------|-----|
| App | http://localhost:5173 |
| API | http://localhost:8000 |
| Health | http://localhost:8000/api/health |
| OpenAPI | http://localhost:8000/docs |

First boot: migrations, then seed when the DB is empty. Rebuild images when `requirements.txt` or `package.json` changes; source is volume-mounted so most code edits hot-reload.

<details>
<summary><strong>Docker: RAG ingest, stop, troubleshoot</strong></summary>

**RAG index in Docker** — knowledge pack at `/data/knowledge_base` (read-only mount); vectors in volume `chroma_data`; model cache in `hf_cache`:

```bash
docker compose exec backend python -m app.services.rag.ingest
```

`docker compose down -v` wipes DB/Chroma/HF cache; run ingest again after a fresh volume.

**Stop**

```bash
docker compose stop          # keep data
docker compose down          # remove containers, keep postgres volume
docker compose down -v       # fresh database + vector cache
```

**Troubleshoot**

```bash
docker compose ps
docker compose logs backend --tail=100
```

Use the `docker-up-local` skill in Cursor for guided startup checks.

</details>

---

## Local setup

```bash
cp .env.example .env
```

### 1. Database

```bash
docker compose up -d postgres
# or see database/setup-notes.md for native PostgreSQL
cd src/backend
alembic upgrade head
python -m app.seed
```

### 2. Backend

```bash
cd src/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL=postgresql://ticket_user:changeme@localhost:5432/tickets_db
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Verify: http://localhost:8000/api/health · http://localhost:8000/docs

**Assistant knowledge base (host)**

```bash
cd src/backend
python -m app.services.rag.ingest          # skip if pack unchanged
python -m app.services.rag.ingest --force # full rebuild
```

Index: `data/chroma/` (git-ignored). First run downloads `sentence-transformers/all-MiniLM-L6-v2`. Configure paths with `KNOWLEDGE_BASE_DIR` and `CHROMA_PATH`.

### 3. Frontend

```bash
cd src/frontend
npm install
export VITE_API_URL=http://localhost:8000
npm run dev
```

Open http://localhost:5173 (use `localhost`, not `127.0.0.1`, so browser origin matches CORS).

### Project layout

```
src/frontend/     React app (pages, AssistantWidget)
src/backend/      FastAPI (routers, services, MCP, RAG)
tests/            Backend integration + frontend unit tests
database/         Migrations and seed notes
data/             Assistant Markdown knowledge pack
```

---

## Running tests

```bash
export DATABASE_URL=postgresql://ticket_user:changeme@localhost:5432/tickets_db
docker compose up -d postgres
pip install -r tests/requirements.txt
pytest tests/backend -v

cd src/frontend && npm test
```

---

## Environment variables

Copy `.env.example` → `.env`. Never commit `.env`.

| Variable | Purpose |
|----------|---------|
| `DATABASE_URL` | Postgres (`postgres` hostname in Docker, `localhost` on host) |
| `JWT_SECRET` | Token signing (placeholder in example) |
| `GEMINI_API_KEY` | Assistant LLM + tools; empty = no grounded RAG / tool loop |
| `GEMINI_MODEL` | Default `gemini-3.5-flash-lite` |
| `KNOWLEDGE_BASE_DIR` | Markdown KB path |
| `CHROMA_PATH` | Vector index directory |
| `VITE_API_URL` | Browser → API (`http://localhost:8000`) |

---

## Documentation

| Artifact | Description |
|----------|-------------|
| [design-notes.md](./design-notes.md) | Architecture and assistant routing |
| [api-contract.md](./api-contract.md) | REST API |
| [ui-flow.md](./ui-flow.md) | Routes and flows |
| [acceptance-criteria.md](./acceptance-criteria.md) | Checklist |
| [requirements-analysis.md](./requirements-analysis.md) | Requirement breakdown |
| [implementation-plan.md](./implementation-plan.md) | Milestones |
| [test-strategy.md](./test-strategy.md) | Testing approach |
| [test-results.md](./test-results.md) | Latest runs |
| [debugging-notes.md](./debugging-notes.md) | Incidents and fixes |
| [reflection.md](./reflection.md) | AI-assisted development reflection |
| [final-ai-usage-summary.md](./final-ai-usage-summary.md) | Curated AI session summary |
| [database/seed-data/README.md](./database/seed-data/README.md) | Seed users and tickets |

### Submission package (M7)

| Artifact | Description |
|----------|-------------|
| [candidate-info.md](./candidate-info.md) | Submission index |
| [pr-description.md](./pr-description.md) | PR-style summary |
| [tool-workflow.md](./tool-workflow.md) | Cursor usage |
| [ai-prompts/](./ai-prompts/) | Curated prompt sessions |
| [code-review-notes.md](./code-review-notes.md) | Review notes |
| [review-fixes.md](./review-fixes.md) | Post-review fixes |

---

## License

Assessment project — not for production use.