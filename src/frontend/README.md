# Frontend

React + Vite + TypeScript SPA for the Support Ticket Management System.

## Run

```bash
npm install
export VITE_API_URL=http://localhost:8000
npm run dev
```

Open http://localhost:5173 and sign in. Default admin on first startup: `admin@admin.com` / `admin` (documented in [database/seed-data/README.md](../../database/seed-data/README.md) — not shown in the UI).

## Build

```bash
npm run build
```

## Features

- JWT login/logout (`sessionStorage`)
- Protected routes with session restore via `/api/auth/me`
- **Team management** (admin only): create, edit, and delete support agents and admins at `/users`
- Ticket list with status/priority filter and title search
- Create ticket with assignee picker
- Ticket detail: edit fields, status actions, comments
- CSV export (self-created tickets only)
- **Knowledge assistant:** a bottom-right chat panel on every protected page. It answers how-to questions, looks up people by name, and proposes ticket changes. Confirm and Cancel (or a typed yes or no) apply or drop a change
- API error display (banner + field errors)
- Professional UI: styled login page and app shell (cards, tables, nav)

## Test

```bash
npm test        # Vitest — 28 component tests
npm run build   # production build
```
