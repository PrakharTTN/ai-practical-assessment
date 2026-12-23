# Design Notes

## Architecture Overview

```
Browser (React/Vite :5173)
    │  JWT Bearer + JSON
    ▼
FastAPI (:8000)
    │                         │
    │  SQLAlchemy             │  assistant/ask
    ▼                         ▼
PostgreSQL (:5432)     orchestrator → MCP or RAG → response / pending action
```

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

Question → response (or confirmable action):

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

- **Frontend:** SPA with React Router; auth token in `sessionStorage`; profile via `/api/auth/me`. The assistant is a panel on every protected page, not its own route
- **Backend:** Layered — routers → services (state machine, auth, tickets, assistant) → models
- **Database:** PostgreSQL with Alembic migrations + idempotent seed script. The vector index is Chroma on disk, not a Postgres table

## Frontend Design

### Structure

```
src/frontend/src/
  api/           # client.ts, auth.ts, tickets.ts, users.ts, assistant.ts
  context/       # AuthContext (login/logout/token/user/role)
  components/    # Layout, ProtectedRoute, AdminRoute, ErrorBanner, AssistantWidget
  pages/         # Login, TicketList, CreateTicket, TicketDetail, Users
  types/         # TypeScript API types
  utils/         # status transition helpers
  test/          # Vitest setup
```

### Routing

| Route | Page | Auth |
|-------|------|------|
| `/login` | LoginPage | Public |
| `/tickets` | TicketListPage | Protected |
| `/tickets/new` | CreateTicketPage | Protected |
| `/tickets/:id` | TicketDetailPage | Protected |
| `/users` | UsersPage | Protected + admin |

### State management

- Auth: React Context + `sessionStorage`; `user` loaded on mount and after login
- Ticket data: local component state, refetched after mutations
- Team page: local form state with create/edit mode; delete asks for confirmation
- Assistant: one conversation id per open panel; the chosen person and a waiting proposal live in component state
- No global ticket store (assessment scope)

### UI / styling

- Login: centered card on gradient background; credentials not displayed
- App shell: sticky header, nav pills, user role chip, card panels, data tables
- Shared design tokens: slate/blue palette, 8–14px border radius, subtle shadows
- Responsive: stacked grids below 900px

### Error handling UI

- `ApiError` class parses `{ error, message, details }`
- `ErrorBanner` for API messages; `success-banner` for team page confirmations
- `getFieldErrors()` maps 422 `details` to form fields
- Status errors shown on detail page without clearing ticket view

## Backend Design

### Routers

| Module | Prefix | Responsibility |
|--------|--------|----------------|
| `auth.py` | `/api/auth` | Login, JWT issuance, current user profile |
| `users.py` | `/api/users` | List users; admin create, update, and delete |
| `tickets.py` | `/api/tickets` | CRUD, status, comments, export |
| `assistant.py` | `/api/assistant` | Ask the assistant; confirm or cancel a proposal |

### Services

- `auth.py` — bcrypt verify/hash, JWT encode/decode
- `ticket_state_machine.py` — **single** status enforcement point. A refused transition can be explained in plain words (`explain_transition`); the allowed transitions are unchanged
- `ticket_service.py` — the ticket operations shared by the REST routes and the MCP tools
- `pending_actions.py` — stores a proposed write and applies it only for the same user and conversation
- `assistant/` — routing, Gemini client, grounded answers, the tool loop, and short conversation memory
- `rag/` — chunking, local embeddings, Chroma, and hybrid retrieval
- `app/mcp/server.py` — the stdio MCP server. It reads `MCP_USER_ID` and `MCP_CONVERSATION_ID` from the environment the backend sets. The model cannot pass either

### Auth & authorization

- `get_current_user` dependency on all protected routes
- `require_admin` dependency on user create, update, and delete
- `created_by` always from JWT, never request body
- Ticket reads and writes, on the REST routes and the MCP tools, allow an admin, the creator, or the assignee. Everyone else gets 404

### User onboarding

- First startup: seed creates default admin (`admin@admin.com` / `admin`)
- Post-login: admin creates, edits, and deletes users via the API. Passwords are bcrypt-hashed server-side
- Delete is refused for the caller's own account, and for a user who created a ticket or a comment

## Assistant

- A how-to question is answered from the knowledge base. The model may cite only chunks that were retrieved
- A ticket question goes to Gemini with the MCP tool list. `confirm_action` and `cancel_action` are not offered. The user confirms through `POST /api/assistant/actions/{id}`, or by typing yes or no
- One change is proposed per question. A status the lifecycle does not allow is refused before a proposal exists, and the reply names the allowed steps
- The last 8 turns are kept in the backend process, keyed by user and conversation, for 2 hours. They are lost on restart and are not shared between workers

## Database Design

See [data-model.md](./data-model.md). Tables: `users`, `tickets`, `comments`, `pending_actions`, with PostgreSQL enums and foreign keys.

## Validation Strategy

| Layer | Mechanism |
|-------|-----------|
| API input | Pydantic schemas (`Field` min/max, enums) |
| DB | NOT NULL, FK, enum types |
| Status | `ticket_state_machine.validate_transition()` |
| UI | HTML5 `required` + display API 422 `details` |

## Error Handling Strategy

Backend returns `{ error, message, details, ...extra }`. Frontend `apiFetch` throws `ApiError` for non-2xx. Invalid status includes `current_status` and `requested_status`.

## Testing Strategy Link

See [test-strategy.md](./test-strategy.md).

- Backend: **256** tests on real PostgreSQL (integration plus unit). A test never calls Gemini unless it installs a fake client
- Frontend: **28** Vitest component tests + manual Docker walkthrough
