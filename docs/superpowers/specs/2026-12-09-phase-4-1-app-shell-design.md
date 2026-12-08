# Phase 4.1 — App shell (short design)

**Intent:** first screen of the MVP shown to 1–2 CAs at the Phase 4 gate. A staff user logs in, sees only their firm's clients, adds a client, and picks a month to work on. The month page is a placeholder that 4.2 fills (uploads + reconcile).

**Goals:** login, client list, add-client form, period picker, Hindi/English UI strings.
**Non-goals:** uploads, reconcile, exception table (4.2–4.5); user management; password reset.
**Anti-goals:** any client data visible across firms; state entered separately from GSTIN and disagreeing with it.

**Constraints:** backend already exists (`/auth/login`, `/auth/me`, `/clients` list/create/get, firm-scoped + RLS, GSTIN checksum validation, 409 on duplicate GSTIN, `state_code = gstin[:2]`). Strings in one place, Hindi + English (CLAUDE.md).

## Approaches
1. **Vite SPA with dev proxy to FastAPI (picked).** `/api/*` proxied to the API; no CORS needed; production can serve the build behind the same origin.
2. SPA calling the API cross-origin with CORS middleware: extra config and an attack surface for no gain now.
3. Server-rendered pages from FastAPI: conflicts with the agreed React stack.

## Decided
- React + Vite + Tailwind + TypeScript in `frontend/`.
- Token in memory + `sessionStorage` (cleared when the tab closes); any 401 → back to login.
- Add-client form: name, GSTIN, optional phone. **State is read-only, derived live from the GSTIN** (e.g. "27 – Maharashtra"); API GSTIN errors shown inline.
- Client list: name, GSTIN, state; search box.
- Period picker: month + year, default previous month; navigates to `/clients/:id/periods/YYYYMM`.
- All UI strings in one module with an English / हिंदी toggle.
- Done check: a seed script creates two firms with clients; an end-to-end test logs in as Firm A and asserts only Firm A's clients appear.

## Left to the builder
Routing library, component structure, test tooling for the e2e check, exact styling.
