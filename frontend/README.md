# Frontend

Next.js (App Router) + TypeScript + Tailwind.

| Route | What it is |
|---|---|
| `/` | Chat page. Renders answers as Markdown with source links, outcome badge and ticket reference. |
| `/api/ask` | Same-origin proxy to the backend's `POST /ask`, with input validation. The browser never sees `BACKEND_URL`. |
| `/login` | Password sign-in for the agent dashboard. |
| `/dashboard` | Stats, requests by category, and the ticket queue (filter by status, change status, edit the drafted reply). |

## Security model

- All env vars are server-only (no `NEXT_PUBLIC_`). `ADMIN_TOKEN` is used only in server code
  (`src/lib/backend.ts`, marked `server-only`).
- The dashboard session cookie is `httpOnly`, `sameSite=lax`, `secure` in production, and holds an HMAC of
  `DASHBOARD_PASSWORD` keyed with `ADMIN_TOKEN`. Changing either value signs everyone out.
- Every Server Action checks the session itself, because Server Actions are public POST endpoints.

## Run locally

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local   # first time only; then fill in the values
npm run dev                          # http://localhost:3000 (the backend must be running on :8000)
```
