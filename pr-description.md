# PR Description

## Summary

Full-stack Support Ticket Management System built with FastAPI, PostgreSQL, and React. Delivers JWT auth, ticket CRUD with an enforced status state machine, comments, CSV export, admin user management, and a knowledge assistant that can read tickets and propose changes for the signed-in user. Includes 256 backend tests on real PostgreSQL and 28 frontend component tests.

README screenshots: `docs/screenshots/Chat1.png`, `Chat2.png`.

## Features Implemented

### Core
- Ticket create, list (search/filter), detail, update, comments
- Status state machine with dedicated endpoint (5 valid, 7+ invalid transitions tested)
- CSV export scoped to authenticated user's created tickets
- JWT authentication; `created_by` from token

### Enhancements
- Default admin on first startup (`admin@admin.com` / `admin`)
- Admin Team page: create, edit, and delete users (admin/support roles)
- Knowledge assistant: retrieval with citation checks, a floating chat panel, MCP ticket tools, and confirmation before any write
- A ticket is visible to an admin, its creator, or its assignee
- Professional login and app shell styling
- Docker Compose full stack (postgres + backend + frontend)
- OpenAPI docs at `/docs`

## Technical Changes

| Area | Details |
|------|---------|
| Backend | FastAPI routers, SQLAlchemy models, Alembic migration, bcrypt + JWT |
| State machine | Single service module; not duplicated in routers |
| Frontend | React Router, AuthContext with `/api/auth/me`, Vitest tests |
| AuthZ | `require_admin` on user create, update, and delete. Ticket access: admin, creator, or assignee |
| Assistant | Gemini for grounded answers and tool calls. MCP stdio server per question. Writes wait in `pending_actions` |

## Database Changes

- Tables: `users`, `tickets`, `comments`, `pending_actions`
- PostgreSQL enums: `user_role`, `ticket_priority`, `ticket_status`
- Migrations: `001_initial_schema.py`, `002_priority_label_and_pending_actions.py` (`tickets.priority_label`)
- Seed: idempotent; default admin + sample agent, tickets, comments

## Testing Done

- `pytest tests/backend` — 256 passed (real PostgreSQL; the model is faked)
- `npm test` — 28 component tests (Vitest + RTL)
- Manual Docker + browser verification (user confirmed the assistant and user delete)

## AI Usage Summary

Cursor Agent with project rules, milestone plan, and skills (`docker-up-local`, `write-state-machine-tests`, `review-ticket-feature`, etc.). **15 curated sessions** in `ai-prompts/`. See `tool-workflow.md`, `final-ai-usage-summary.md`, and `debugging-notes.md`.

## Screenshots / Demo Notes

- Frontend: http://localhost:5173
- API docs: http://localhost:8000/docs
- Login as `admin@admin.com` / `admin` → Tickets, Team, export, status workflow, and the chat button

## Known Limitations

- No delete ticket or comment endpoints
- No role-based ticket transition restrictions
- Conversation memory is in the backend process: it is lost on restart and is not shared between workers
- The 40-question retrieval set has not been scored against the live Gemini model
- No E2E browser automation suite
- Dev credentials in seed docs only — not production-safe

## Future Improvements

- Password reset / invite flow
- Audit log for user and status changes
- E2E tests (Playwright)
- Production-hardened Docker images
