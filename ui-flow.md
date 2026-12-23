# UI Flow

## Authentication Flow

1. User visits any protected route (`/tickets`, `/tickets/new`, `/tickets/:id`, `/users`)
2. `ProtectedRoute` checks JWT in `sessionStorage`; if present, loads profile via `GET /api/auth/me`
3. If missing or invalid → redirect to `/login` (preserves `from` location)
4. User submits email + password → `POST /api/auth/login` → `GET /api/auth/me`
5. On success: token stored, user profile in context, redirect to intended page
6. On failure: error banner with API `message` (no seeded credentials shown on login page)
7. **Logout:** header "Sign out" clears token and profile → redirect to `/login`

**First startup:** default admin `admin@admin.com` / `admin` (documented in `database/seed-data/README.md` only).

## Ticket List Flow

1. After login, user lands on `/tickets`
2. Table shows all tickets from `GET /api/tickets`
3. **Filters:** status dropdown, priority dropdown, title search → Apply resubmits query
4. Row title link → `/tickets/:id`
5. **Export:** "Export My Tickets" → `GET /api/tickets/export` → browser download
6. **New ticket:** nav link → `/tickets/new`

## Create Ticket Flow

1. User opens `/tickets/new`
2. Fills title, description, priority, optional assignee (from `GET /api/users`)
3. Submit → `POST /api/tickets`
4. Validation errors map to field labels via `details`
5. Success → redirect to new ticket detail page

## Ticket Detail Flow

1. User opens `/tickets/:id` → `GET /api/tickets/{id}` with comments
2. **Workflow panel:** status action buttons for allowed transitions only
3. **Edit form:** update title, description, priority, assignee → `PATCH /api/tickets/{id}`
4. Status is read-only in edit form (not in PATCH body)
5. **Comments:** list shown; add via form → `POST /api/tickets/{id}/comments`
6. Page reloads comments after post

## Status Change Flow

1. Detail page shows buttons only for **allowed** next statuses (derived from `getAllowedTransitions`)
2. Click button → `PATCH /api/tickets/{id}/status`
3. Invalid transition: error banner shows API `message` (ticket detail remains visible)
4. Valid transition: status badge updates

### Allowed actions by status

| Current | Buttons shown |
|---------|---------------|
| `open` | In progress, Cancelled |
| `in_progress` | Resolved, Cancelled |
| `resolved` | Closed |
| `closed` | *(none)* |
| `cancelled` | *(none)* |

## Team Management Flow (admin only)

1. Admin sees **Team** in header nav
2. `/users` — two-column layout: create/edit form + user table
3. **Create:** fill name, email, password, role (Support or Admin) → `POST /api/users`
4. **Edit:** click Edit on a row → form switches to edit mode; password optional (blank = unchanged)
5. Save → `PATCH /api/users/{id}`; Cancel clears edit mode
6. **Delete:** click Delete on a row → confirm. The signed-in admin's own row has Delete disabled. `DELETE /api/users/{id}` removes the account. Tickets they were assigned to stay and become unassigned. If they created a ticket or a comment, the request is refused and the banner explains why.
7. Support agents redirected away from `/users` (no nav link)

## CSV Export Flow

1. From ticket list, click "Export My Tickets"
2. Authenticated request to `/api/tickets/export`
3. Blob download as `tickets_export.csv`
4. Contains only tickets where `created_by` = logged-in user

## Error States

| Scenario | UI behavior |
|----------|-------------|
| 401 unauthorized | Redirect to login (protected routes) |
| 403 forbidden | Error banner (e.g. agent on user endpoints) |
| 422 validation | Field errors under inputs + banner |
| 400 invalid status | Banner on detail page; status unchanged |
| 404 not found | Banner + back link |
| 409 duplicate email | Banner + field error on team form |
| 409 cannot delete user | Banner on the team page; the user stays in the table |
| Network failure | Generic connection error banner |

## Navigation Map

```
/login                    LoginPage (public)
/tickets                  TicketListPage (protected)
/tickets/new              CreateTicketPage (protected)
/tickets/:id              TicketDetailPage (protected)
/users                    UsersPage (protected, admin only)
/                         → redirect /tickets
```

## Layout (protected)

Sticky header: **Support Desk** brand | Tickets | New Ticket | Team *(admin)* | user chip (name + role) | Sign out

A chat button sits at the bottom right of every protected page. It opens a panel over the current page; there is no assistant route.

App shell uses card-based panels, data tables, and consistent styling with the login page (gradient background, rounded panels, focus states).

## Knowledge Assistant Flow

1. The bottom-right button opens the panel over a dimmed backdrop. The header shows **Support assistant**; the first message explains tickets and how-to help
2. User types a question (Enter sends, Shift+Enter adds a line) → `POST /api/assistant/ask`
3. The panel shows only the reply, as a chat message. Document names, citations, and similarity scores stay on the server and are not shown
4. The chat keeps the last 8 turns of each conversation for up to 2 hours, so a follow-up such as "who is it assigned to?" can refer to the ticket just discussed. Knowledge-base answers come only from the knowledge pack. Memory is lost when the backend restarts
5. A short name or email, such as "john", lists every matching person with their email. Clicking one sets them as the assignee for this chat; Clear removes that choice. A normal question still goes to the knowledge base
6. Ticket questions ("what tickets are open", "create a ticket for the printer") are answered with the ticket tools as the signed-in user. The model can read tickets and propose changes; it cannot confirm them
7. A proposed change shows its summary with **Confirm** and **Cancel** buttons. Typing "yes" or "no" does the same while it is waiting. The result appears as a message, and the proposal is closed
8. API failures (for example the index not built) appear as an error message in the thread
