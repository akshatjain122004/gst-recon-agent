# Phase 4.1 App Shell Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A React app where a staff user logs in, sees only their firm's clients, adds a client, and opens a client's month (placeholder page for 4.2).

**Architecture:** Vite SPA in `frontend/`; dev server proxies `/api/*` to FastAPI on `127.0.0.1:8000` (prefix stripped), so no CORS. The backend already provides `/auth/login`, `/auth/me`, `/clients` (list/create/get, firm-scoped + RLS). Backend additions: a `/meta/states` endpoint (single source for state names) and a dev seed command. An end-to-end Playwright test against the real API proves firm isolation.

**Tech Stack:** React 18, TypeScript, Vite, Tailwind CSS v4, react-router v7, Vitest + Testing Library + jsdom, Playwright; backend FastAPI/pytest as existing.

**Spec:** `docs/superpowers/specs/2026-12-09-phase-4-1-app-shell-design.md`

## Global Constraints

- State is **never typed in**: it is derived from GSTIN chars 1–2 and shown read-only as `"27 – Maharashtra"`.
- Token kept in memory + `sessionStorage` key `gst.token`; never `localStorage`. Any 401 clears it and routes to `/login`.
- All UI strings in `frontend/src/strings.ts`, `en` and `hi` with identical keys (enforced by type). Language choice in `localStorage` key `gst.lang`, default `en`.
- Period format `YYYYMM`; default period = month before today.
- Secrets only in `.env`: the seed password comes from `DEV_SEED_PASSWORD`, never hard-coded.
- No client-data endpoint without a firm-isolation test (CLAUDE.md rule 4). `/meta/states` is not client data but still requires auth.
- `ruff check . && ruff format --check .` and `npm run lint && npm run typecheck` stay clean.

## Review Focus

1. **Session expires mid-use** (JWT 480 min): the next API call gets 401 → token cleared, user lands on `/login`, not a broken page. Test in Task 3.
2. **GSTIN typed lower-case or with spaces** (`" 27abcde1234f1z5 "`): preview still shows the state; request sends the trimmed upper-case value. Test in Task 4.
3. **Duplicate GSTIN** (API 409): the API's message appears next to the GSTIN field, form keeps its values. Test in Task 4.
4. **Bad period in a pasted URL** (`/clients/<id>/periods/202613`, `abc`): "invalid month" message with a link back, no crash, no API call with the bad value. Test in Task 5.
5. **Firm with no clients yet**: an empty state inviting "Add client", not a blank table. Test in Task 4.

---

### Task 1: Backend — `/meta/states` and dev seed

**Files:**
- Create: `app/api/meta.py`, `app/devseed.py`
- Modify: `app/main.py` (include `meta.router`), `.env.example` (add `DEV_SEED_PASSWORD=`), `Makefile` (target `seed: $(RUN) python -m app.devseed`)
- Test: `tests/api/test_meta.py`, `tests/test_devseed.py`

**Interfaces:**
- Produces: `GET /meta/states` → `list[{"code": str, "name": str}]` sorted by code, from `app.core.gstin.STATE_CODES`; 401 without token.
- Produces: `seed_demo(engine: Engine, password: str) -> list[SeededDemoFirm]` in `app/devseed.py`; `SeededDemoFirm(firm_name: str, email: str, client_names: list[str])`. Firms: `Demo Firm A` (user `a@demo.test`, clients `Sharma Traders` 27, `Gupta Steel` 09) and `Demo Firm B` (user `b@demo.test`, client `Verma Textiles` 24). GSTINs built with `testdata.gstin.make_gstin`. Idempotent: skips a firm whose user email already exists. `python -m app.devseed` uses `Settings.migration_database_url`, refuses unless `ENV=dev` or `ENV=test`, and exits non-zero if `DEV_SEED_PASSWORD` is empty.

- [ ] **Step 1: Write failing tests**

```python
# tests/api/test_meta.py
def test_states_requires_auth(client):
    assert client.get("/meta/states").status_code == 401


def test_states_lists_codes(client, firm_a):
    rows = client.get("/meta/states", headers=login(client, firm_a.email)).json()
    assert {"code": "27", "name": "Maharashtra"} in rows
    assert [r["code"] for r in rows] == sorted(r["code"] for r in rows)


# tests/test_devseed.py  (pytestmark = pytest.mark.db; uses clean_db, client)
def test_seed_creates_two_isolated_firms(clean_db, client):
    seed_demo(clean_db, PASSWORD)
    names = [c["name"] for c in client.get("/clients", headers=login(client, "a@demo.test")).json()]
    assert names == ["Gupta Steel", "Sharma Traders"]
    names_b = [
        c["name"] for c in client.get("/clients", headers=login(client, "b@demo.test")).json()
    ]
    assert names_b == ["Verma Textiles"]


def test_seed_is_idempotent(clean_db, client):
    seed_demo(clean_db, PASSWORD)
    seed_demo(clean_db, PASSWORD)
    assert len(client.get("/clients", headers=login(client, "a@demo.test")).json()) == 2
```

- [ ] **Step 2:** `uv run pytest tests/api/test_meta.py tests/test_devseed.py -q` → FAIL (404 / ImportError).
- [ ] **Step 3:** Implement `meta.py` (router prefix `/meta`, depends on `Ctx` for auth) and `devseed.py` (inserts via owner engine like `tests/conftest.seed_firm`, role `staff`).
- [ ] **Step 4:** Same command → PASS; `make lint` clean.
- [ ] **Step 5:** Commit `phase 4.1: states endpoint and dev seed`.

### Task 2: Frontend scaffold, strings, period helpers, CI job

**Files:**
- Create: `frontend/` via `npm create vite@latest frontend -- --template react-ts`, then add `tailwindcss @tailwindcss/vite react-router vitest @testing-library/react @testing-library/user-event @testing-library/jest-dom jsdom`
- Create: `frontend/vite.config.ts` (proxy `/api` → `http://127.0.0.1:8000`, `rewrite: p => p.replace(/^\/api/, "")`; vitest `environment: "jsdom"`, setup file), `frontend/src/strings.ts`, `frontend/src/i18n.tsx`, `frontend/src/period.ts`
- Modify: `.github/workflows/ci.yml` (new job `frontend`: Node 22, `npm ci`, `npm run lint`, `npm run typecheck`, `npm test -- --run`, `npm run build`), `.gitignore` (`frontend/node_modules`, `frontend/dist`, `frontend/test-results`)
- Test: `frontend/src/period.test.ts`, `frontend/src/i18n.test.tsx`

**Interfaces:**
- Produces: `strings.ts` exports `en` (object literal, `as const`), `type Strings = { [K in keyof typeof en]: string }`, `hi: Strings`, `type Lang = "en" | "hi"`.
- Produces: `i18n.tsx` exports `LangProvider`, `useT(): { t: Strings; lang: Lang; setLang(l: Lang): void }` (persists `gst.lang`).
- Produces: `period.ts` exports `defaultPeriod(today: Date): string`, `parsePeriod(s: string): { year: number; month: number } | null` (month 1–12, year 2017–2099, exactly 6 digits), `formatPeriod(p: string, lang: Lang): string` (`"October 2026"` / `"अक्टूबर 2026"` via `Intl.DateTimeFormat` `en-IN` / `hi-IN`).
- Produces: npm scripts `dev`, `build`, `lint`, `typecheck` (`tsc -b --noEmit`), `test`, `e2e`.

- [ ] **Step 1: Write failing tests**

```ts
// period.test.ts
expect(defaultPeriod(new Date(2026, 11, 9))).toBe("202611");
expect(defaultPeriod(new Date(2027, 0, 15))).toBe("202612");
expect(parsePeriod("202610")).toEqual({ year: 2026, month: 10 });
for (const bad of ["202613", "202600", "abc", "20261", "2026100"]) expect(parsePeriod(bad)).toBeNull();
expect(formatPeriod("202610", "en")).toBe("October 2026");
// i18n.test.tsx: render a consumer of useT inside LangProvider; clicking a button calling setLang("hi")
// changes rendered t.appTitle to hi.appTitle and localStorage["gst.lang"] === "hi".
```

- [ ] **Step 2:** `cd frontend && npm test -- --run` → FAIL.
- [ ] **Step 3:** Implement the three modules. Strings needed across tasks (add as you go; `hi` must match): `appTitle`, `login`, `email`, `password`, `loginFailed`, `logout`, `clients`, `search`, `addClient`, `name`, `gstin`, `phone`, `state`, `save`, `cancel`, `noClients`, `period`, `open`, `invalidPeriod`, `backToClients`, `periodComingSoon`, `sessionExpired`.
- [ ] **Step 4:** `npm test -- --run && npm run typecheck && npm run lint && npm run build` → all pass.
- [ ] **Step 5:** Commit `phase 4.1: frontend scaffold, strings and period helpers`.

### Task 3: API client and login

**Files:**
- Create: `frontend/src/api.ts`, `frontend/src/auth.tsx`, `frontend/src/pages/LoginPage.tsx`, `frontend/src/App.tsx` (routes), `frontend/src/main.tsx`
- Test: `frontend/src/api.test.ts`, `frontend/src/pages/LoginPage.test.tsx`

**Interfaces:**
- Produces: `api.ts`: `class ApiError extends Error { status: number; detail: unknown }`; `apiFetch<T>(path: string, init?: RequestInit): Promise<T>` (prefixes `/api`, adds `Authorization: Bearer`, JSON body helper; on 401 calls `clearToken()` then dispatches `window` event `"gst:unauthorized"` and throws `ApiError`); `login(email, password): Promise<void>` (form-urlencoded `username`/`password` to `/auth/login`, stores token); `getToken(): string | null`; `clearToken(): void`. Types `Me`, `Client` (`id, name, gstin, state_code, phone, created_at`), `StateRow`.
- Produces: `auth.tsx`: `AuthProvider`, `useAuth(): { me: Me | null; loading: boolean; logout(): void }` (loads `/auth/me` when a token exists; listens for `gst:unauthorized`), `RequireAuth` route wrapper → `<Navigate to="/login" state={{ expired }}>`.
- Routes: `/login`, `/` → redirect `/clients`, `/clients`, `/clients/:clientId/periods/:period`.

- [ ] **Step 1: Write failing tests** (mock `fetch` with `vi.fn`)

```ts
// api.test.ts
test("login stores token in sessionStorage", ...)          // sessionStorage.getItem("gst.token") === "tok"; localStorage empty
test("apiFetch sends bearer and /api prefix", ...)         // fetch called with "/api/clients", header "Bearer tok"
test("401 clears token and fires gst:unauthorized", ...)   // getToken() === null; listener called once; rejects ApiError status 401
// LoginPage.test.tsx
test("wrong password shows loginFailed, stays on page", ...)
test("success navigates to /clients", ...)
test("expired state shows sessionExpired message", ...)
```

- [ ] **Step 2:** `npm test -- --run` → FAIL.
- [ ] **Step 3:** Implement. Header shows firm user's `full_name`, language toggle (EN / हिं), logout.
- [ ] **Step 4:** tests, typecheck, lint pass.
- [ ] **Step 5:** Commit `phase 4.1: login and API client`.

### Task 4: Client list and add-client form

**Files:**
- Create: `frontend/src/pages/ClientsPage.tsx`, `frontend/src/components/AddClientForm.tsx`, `frontend/src/gstin.ts`
- Test: `frontend/src/pages/ClientsPage.test.tsx`, `frontend/src/components/AddClientForm.test.tsx`, `frontend/src/gstin.test.ts`

**Interfaces:**
- Consumes: `apiFetch`, `Client`, `StateRow`, `useT`.
- Produces: `gstin.ts`: `normaliseGstin(s: string): string` (trim, remove inner spaces, uppercase); `statePreview(gstin: string, states: StateRow[]): string | null` → `"27 – Maharashtra"` once ≥2 chars and code known, else `null`. No client-side checksum: the API is the authority.
- `ClientsPage`: fetches `/clients` and `/meta/states`; table name / GSTIN / state; search filters by name or GSTIN (case-insensitive); each row has the period picker from Task 5 (until then a link to `/clients/:id/periods/<defaultPeriod>`).
- `AddClientForm({ states, onCreated(c: Client) })`: fields name, GSTIN, phone (optional); state shown read-only; POST `/clients`; 422 → the pydantic `msg` for `gstin` under that field; 409 → `detail` under GSTIN; values kept on error.

- [ ] **Step 1: Write failing tests**

```ts
expect(normaliseGstin(" 27abcde1234f1z5 ")).toBe("27ABCDE1234F1Z5");
expect(statePreview("27ab", states)).toBe("27 – Maharashtra");
expect(statePreview("99", states)).toBeNull();
// ClientsPage: renders only the rows the API returns; search "gupta" hides "Sharma Traders";
//   empty list → noClients text and an addClient button
// AddClientForm: typing lower-case GSTIN shows preview and POST body has gstin "27ABCDE1234F1Z5";
//   409 {detail:"A client with this GSTIN already exists"} → text shown, name input still has value;
//   success → onCreated called with the returned client
```

- [ ] **Step 2–4:** fail → implement → pass (tests, typecheck, lint).
- [ ] **Step 5:** Commit `phase 4.1: client list and add-client form`.

### Task 5: Period picker and client-month page

**Files:**
- Create: `frontend/src/components/PeriodPicker.tsx`, `frontend/src/pages/PeriodPage.tsx`
- Modify: `ClientsPage.tsx` (use `PeriodPicker` per row)
- Test: `frontend/src/components/PeriodPicker.test.tsx`, `frontend/src/pages/PeriodPage.test.tsx`

**Interfaces:**
- Consumes: `defaultPeriod`, `parsePeriod`, `formatPeriod`, `apiFetch`.
- Produces: `PeriodPicker({ clientId: string })`: month `<select>` (localised names) + year `<select>` (2017 → current year), defaults to `defaultPeriod(new Date())`, "Open" navigates to `/clients/:clientId/periods/YYYYMM`. No future months enabled.
- `PeriodPage`: validates `:period` with `parsePeriod` **before** any fetch; invalid → `invalidPeriod` + link `backToClients`. Valid → GET `/clients/:id` (404 → "Client not found" + back link), heading `"<client name> · <formatPeriod>"`, GSTIN, and `periodComingSoon` placeholder.

- [ ] **Step 1: Write failing tests**

```ts
// PeriodPicker: with system time 2026-12-09, defaults to Nov 2026; choosing Oct → navigates to "/clients/c1/periods/202610"
// PeriodPage: "/clients/c1/periods/202613" → invalidPeriod shown, fetch not called
// PeriodPage: valid period → heading contains "Sharma Traders" and "October 2026"
// PeriodPage: 404 from /clients/c1 → not-found text, back link
```

- [ ] **Step 2–4:** fail → implement → pass.
- [ ] **Step 5:** Commit `phase 4.1: period picker and client-month page`.

### Task 6: End-to-end isolation check (Done-when)

**Files:**
- Create: `frontend/playwright.config.ts` (`webServer`: `npm run dev -- --port 5173`, `reuseExistingServer: true`; baseURL `http://127.0.0.1:5173`), `frontend/e2e/isolation.spec.ts`
- Modify: `.github/workflows/ci.yml` (in the `test` job after pytest: set up Node 22, `uv run alembic upgrade head` against the test DB with `MIGRATION_DATABASE_URL`, `ENV=test DEV_SEED_PASSWORD=<ci throwaway> uv run python -m app.devseed`, start `uv run uvicorn app.main:app --port 8000 &` with `DATABASE_URL`=test app URL and a CI `JWT_SECRET`, `npx playwright install --with-deps chromium`, `npm run e2e`), `Makefile` (`e2e: cd frontend && npm run e2e`), `CLAUDE.md` Commands (`make seed`, `cd frontend && npm test`, `npm run e2e`)
- Env for the test: `E2E_PASSWORD` (falls back to failing the test with a clear message if unset; never hard-coded).

**Interfaces:**
- Consumes: seeded users/clients from Task 1; all pages above.

- [ ] **Step 1: Write the test**

```ts
test("firm A sees only its own clients", async ({ page }) => {
  // log in as a@demo.test → /clients rows exactly ["Gupta Steel", "Sharma Traders"]; "Verma Textiles" absent
  // open Sharma Traders' default period → heading has "Sharma Traders"
});
test("firm B cannot open firm A's client by URL", async ({ page }) => {
  // log in as b@demo.test, goto a Firm A client id (read from Firm A's list in a prior API call) → not-found text
});
// Adding a client is covered by AddClientForm unit tests + tests/api/test_clients.py;
// it is left out here so repeated local runs don't hit the duplicate-GSTIN 409.
```

- [ ] **Step 2:** With API running on seeded dev DB: `cd frontend && E2E_PASSWORD=… npm run e2e` → PASS (tests exercise finished pages, so they should pass first time; if one fails, debug before continuing).
- [ ] **Step 3:** Push branch; CI `frontend` and `test` jobs green.
- [ ] **Step 4:** Commit `phase 4.1: e2e firm isolation check`; land on `main` per the cherry-pick rule as one squash commit `phase 4.1: app shell`.
