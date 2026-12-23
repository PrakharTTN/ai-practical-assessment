# Screenshots

| File | Shows |
|------|--------|
| `login.png` | Sign-in page (Support Desk branding) |
| `tickets-list.png` | Ticket list, navigation, export control |
| `tickets-filter.png` | Search + **Apply Filters** on the list |
| `ticket-detail.png` | Single ticket — fields, status, assignee, comments |
| `team-users.png` | Admin **Team Members** page |
| `Chat1.png` | Assistant on the ticket list — lookup and assignee change awaiting confirm |
| `Chat2.png` | Confirmed update and knowledge-base lifecycle answer |

Embedded in the root [README.md](../../README.md).

To refresh: open http://localhost:5173 (`admin@admin.com` / `admin` — [database/seed-data/README.md](../../database/seed-data/README.md)), capture at ~1280×800, overwrite PNGs here. Use `localhost` in the URL (not `127.0.0.1`) so login matches API CORS.

Optional automation: `scripts/capture-readme-screenshots.cjs` (Playwright via Docker; see script header). Legacy: `scripts/capture-assistant-screenshot.mjs` for a single assistant frame.