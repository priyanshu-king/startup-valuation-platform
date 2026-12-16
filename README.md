<div align="center">

<img src="docs/banner.svg" alt="Startup Valuation Platform" width="100%" />

### Know what your startup is worth, and exactly why.

A full-stack founder workspace for model-based valuation, financial planning, runway, fundraising, and execution roadmaps.

<p>
  <img src="https://img.shields.io/badge/React-18-149ECA?style=for-the-badge&logo=react&logoColor=white" alt="React 18" />
  <img src="https://img.shields.io/badge/Vite-5-646CFF?style=for-the-badge&logo=vite&logoColor=white" alt="Vite 5" />
  <img src="https://img.shields.io/badge/FastAPI-0.115-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/SQLAlchemy-2.0-D71F00?style=for-the-badge&logo=sqlalchemy&logoColor=white" alt="SQLAlchemy 2.0" />
  <img src="https://img.shields.io/badge/Tailwind-3-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white" alt="Tailwind CSS 3" />
</p>

<p>
  <a href="https://github.com/priyanshu-king/startup-valuation-platform/actions"><img src="https://github.com/priyanshu-king/startup-valuation-platform/actions/workflows/ci.yml/badge.svg" alt="CI status" /></a>
  <img src="https://img.shields.io/github/last-commit/priyanshu-king/startup-valuation-platform?color=7c3aed" alt="Last commit" />
  <img src="https://img.shields.io/github/repo-size/priyanshu-king/startup-valuation-platform?color=0891b2" alt="Repo size" />
</p>

<p>
  <a href="#-features">Features</a> ·
  <a href="#-architecture">Architecture</a> ·
  <a href="#-quick-start">Quick start</a> ·
  <a href="#-api-at-a-glance">API</a> ·
  <a href="#-security">Security</a> ·
  <a href="#-tests">Tests</a>
</p>

</div>

> **Important:** Valuations and financial projections are estimates based on user-provided inputs and disclosed model assumptions. They are not certified appraisals, investment advice, or guarantees.

---

## ✨ Features

| | Module | What you get |
| :-: | --- | --- |
| 📊 | **Valuation engine** | Guided profile, financials, business and market intake, then a deterministic estimate with method breakdown, assumptions, data-completeness, limitations and low/base/high scenarios. |
| 💸 | **Financial planner** | 12/24-month (up to 60) forecasts with gross margin, planned hires, profit/loss and cash, plus best/base/worst scenarios and charts. Saved per account. |
| ⏳ | **Runway calculator** | Net burn, runway at today's burn and with growth, estimated cash-out month, break-even month and risk warnings. Saved per account. |
| 🤝 | **Fundraising and cap table** | Pre/post-money, dilution, use of funds, investor allocation, and a cap table with pre-money option-pool top-up. Saved per account. |
| 🗺️ | **Startup roadmap** | Ten-phase plan from just an idea, with dates, dependencies, a timeline and a technical or operational architecture (rule-based templates, not an AI service). Save, edit, export. |
| ✅ | **Progress tracker** | Projects, milestones and tasks with deadlines, priorities, notes, overdue and upcoming views. Percentages come only from real task states. |
| 📄 | **Reports and PDF** | PDFs for valuations, forecasts, runway, fundraising, cap tables, roadmaps and progress — rendered from saved data, with charts, observations and limitations. |
| ⚙️ | **Settings** | Name, photo, currency, financial year, date format, theme, default assumptions, password change, active sessions, data export, workspace and account deletion. |
| 💳 | **Pricing** | Free / Pro / Advisor comparison. Everything is free during the preview; subscriptions and payments are **not** implemented. |

**Why it's different:** every number is traceable. The engine does not invent comparable-company data, and every assumption is shown next to the result.

## 🖼️ Product tour

The app uses a cream and forest-green identity with an optional dark theme for the workspace (Settings → Preferences).

<div align="center">
  <table>
    <tr>
      <td><b>Founder workspace</b></td>
      <td><b>Valuation calculator</b></td>
    </tr>
    <tr>
      <td><img src="docs/screenshots/workspace.png" alt="Founder workspace" width="100%" /></td>
      <td><img src="docs/screenshots/valuation.png" alt="Valuation calculator" width="100%" /></td>
    </tr>
    <tr>
      <td><b>Settings</b></td>
      <td><b>About</b></td>
    </tr>
    <tr>
      <td><img src="docs/screenshots/settings.png" alt="Settings" width="100%" /></td>
      <td><img src="docs/screenshots/about.png" alt="About" width="100%" /></td>
    </tr>
  </table>
</div>

> **Privacy note:** blur or crop your email address in any screenshots you add to `docs/screenshots/` before committing, since this repository is public.

## 🧠 How the valuation works

```mermaid
flowchart LR
    A[Founder inputs] --> B[Revenue multiple by stage]
    A --> C[Growth-adjusted multiple]
    A --> D[Berkus-inspired, pre-revenue]
    B --> E[Average of applicable methods]
    C --> E
    D --> E
    A --> F[Market ceiling: 25% of SOM]
    E --> G[Base value]
    G --> H[Low 75% / High 135%]
    F -. sanity cap .-> G
```

## 🏗️ Architecture

```mermaid
flowchart LR
    Founder[Founder] --> UI[React + Vite workspace]
    UI -->|JSON API and session cookie| API[FastAPI]
    API --> Engine[Valuation and financial services]
    API --> DB[(SQLite by default)]
    UI --> Local[Browser-only preferences and drafts]
```

| Layer | Technology |
| --- | --- |
| Frontend | React 18, Vite, Tailwind CSS, React Router, React Hook Form + Zod, Recharts, Framer Motion, Three.js |
| Backend | FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, database-backed rate limiting, Resend email (verification, password reset and optional admin notices for new registrations), ReportLab PDFs |
| Security | Argon2 hashing, revocable DB-backed sessions, CSRF protection |
| Delivery | GitHub Actions CI for backend tests, frontend tests and build |

## 🗂️ Project structure

```text
├── backend/
│   ├── routes/       # routers and endpoints (auth, account, valuation, reports, scenarios, roadmaps, progress, health)
│   ├── core/         # config, security, rate limiting
│   ├── models/       # SQLAlchemy models
│   ├── schemas/      # Pydantic schemas
│   ├── services/     # valuation engine, planning calculations, PDF reports
│   ├── alembic/      # database migrations
│   └── tests/        # pytest suite
├── frontend/src/
│   ├── components/   # landing, valuation wizard, workspace tools, UI kit
│   ├── pages/        # routes
│   └── services/     # API client and financial calculations
└── .github/workflows # CI
```

The valuation engine uses founder-entered figures and illustrative stage revenue multiples; it does not fetch or invent comparable-company data. Forecasts are scenario estimates, not verified actuals. Planning formulas exist twice — `frontend/src/services/financialCalculations.js` for live previews and `backend/services/planning_service.py`, which recomputes every saved scenario — and `backend/tests/fixtures/planning_cases.json` (hand-calculated cases) is run by both test suites to keep them identical.

## 🚀 Quick start

### Requirements

- Python 3.10 or later
- Node.js 18 or later

### 1. Install backend dependencies

Run these commands from the repository root in PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. Prepare the database

Back up any existing database before applying migrations. Then run:

```powershell
Set-Location .\backend
..\.venv\Scripts\python.exe -m alembic -c ..\alembic.ini upgrade head
```

For a fresh database, this creates the schema. Existing valuation rows are intentionally left unowned; ownership is never guessed or backfilled.

### 3. Start the API

In a PowerShell window:

```powershell
Set-Location .\backend
..\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

The API health check and interactive docs are available at `http://localhost:8000/api/health` and `http://localhost:8000/api/docs`. The interactive docs (`/api/docs`, `/api/redoc`, `/api/openapi.json`) exist in development only; with `ENVIRONMENT=production` they are switched off and answer 404.

### 4. Start the frontend

In a second PowerShell window:

```powershell
Set-Location .\frontend
npm ci
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` requests to `http://127.0.0.1:8000`. Set `VITE_API_PROXY_TARGET` to use a different backend; `VITE_API_BASE_URL` can configure a direct API base URL.

## Environment configuration

The backend reads environment variables (or a local `.env` file) from its working directory. Copy `.env.example` to `backend/.env` only if you need to customize local settings. Never commit `.env` files or real credentials. The valuation calculation and roadmap templates do not require an LLM API key.

For production, set `ENVIRONMENT=production`, `DEBUG=false`, and explicit HTTPS-only `CORS_ORIGINS`. Configure secret management, TLS, database access controls, backups, tested restoration, retention, and monitoring before accepting real customer data. Production also requires Resend email settings and `CLIENT_IP_HEADER` — see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## 🔌 API at a glance

| Area | Route |
| --- | --- |
| Public site | `/` |
| Valuation | `/valuation` |
| Roadmap landing and intake | `/roadmap`, `/roadmap/new` |
| Founder workspace | `/app` |
| Financial planner and runway | `/app/financial-planner`, `/app/runway` |
| Reports and settings | `/app/reports`, `/app/settings` |

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Backend health |
| `POST` | `/api/auth/register` | Register and start a session |
| `POST` | `/api/auth/login` | Authenticate and start a session |
| `GET` | `/api/auth/me` | Read the current user and CSRF token |
| `POST` | `/api/auth/logout` | Revoke the current session |
| `POST` | `/api/valuation/calculate` | Calculate and save an owned valuation |
| `GET` | `/api/valuation/{id}` | Retrieve an owned saved valuation |
| `GET` | `/api/reports` | List the signed-in user's reports |
| `GET` | `/api/reports/{id}` | Read an owned report and its assumptions |
| `GET` | `/api/reports/{id}/pdf` | Generate an owned PDF on demand |
| `DELETE` | `/api/reports/{id}` | Delete an owned report and valuation |
| `GET` | `/api/auth/session` | Sign-in status (200 for anonymous visitors) |
| `GET/POST` | `/api/scenarios` | List / save planning scenarios (`financial_plan`, `runway`, `fundraising`, `cap_table`) — results recomputed on the server |
| `GET/PUT/DELETE` | `/api/scenarios/{id}` | Read / update / delete; `GET /api/scenarios/{id}/pdf` for the PDF |
| `GET/POST` | `/api/roadmaps` | List / save roadmaps; `/{id}` read, update, delete; `/{id}/pdf`; `POST /{id}/track` creates a progress project |
| `GET/POST` | `/api/projects` | Progress projects; `/{id}` read, update, delete; `/{id}/pdf`; `POST /{id}/milestones` |
| `PATCH/DELETE` | `/api/milestones/{id}`, `/api/tasks/{id}` | Update or delete; `POST /api/milestones/{id}/tasks` adds a task |
| `GET` | `/api/progress/summary` | Overdue tasks and upcoming milestones |
| `GET/PATCH/PUT` | `/api/account`, `/profile`, `/avatar`, `/preferences` | Account settings |
| `POST` | `/api/account/password` | Change password (signs out other sessions) |
| `GET/DELETE/POST` | `/api/account/sessions`, `/sessions/{id}`, `/sessions/revoke-others` | Active sessions |
| `GET` | `/api/account/export` | Download all of your data as JSON |
| `POST/DELETE` | `/api/account/delete-workspace`, `/api/account` | Delete saved data / delete the account |

Valuation requests contain `profile`, `financials`, `business`, and `market` objects. `stage` must be one of `idea`, `pre_seed`, `seed`, `series_a`, `series_b`, or `series_c_plus`; `business_model` must be one of `saas`, `marketplace`, `ecommerce`, `fintech`, `edtech`, `healthtech`, or `other`. Market sizes are entered in INR crore and must satisfy `TAM >= SAM >= SOM`.

## Valuation and forecast assumptions

Revenue methods use annual revenue (or monthly revenue × 12 when annual revenue is absent) and an illustrative stage multiple. A growth-adjusted method applies a configured premium; a Berkus-inspired estimate is used for pre-revenue startups. The base is the simple average of applicable methods, excluding the market-ceiling method, which is a sanity cap of 25% of submitted SOM. Low and high scenarios are 75% and 135% of base.

Where inputs allow, the response also includes financial-health, growth, investor-readiness, runway, and LTV/CAC signals. These are model-derived indicators, not independent diligence.

Planning scenarios, roadmaps, progress and preferences are saved per account (the investor-readiness checklist remains browser-only). Currency settings change display formatting only; they do not convert values or change valuation calculations. Forecasts compound entered monthly revenue and operating costs by their monthly growth assumptions; cost of revenue = revenue × (1 − gross margin); planned hires add a fixed monthly cost from their start month; profit/loss = revenue − cost of revenue − operating costs; closing cash carries forward. Best/worst cases shift monthly revenue growth by ± the scenario spread. Projections exclude taxes, financing changes, working capital, and seasonality.

## 🔒 Security

- Authentication uses Argon2 password hashes and opaque, revocable database-backed sessions (stored hashed). Cookies are HttpOnly, SameSite Strict, Secure in production and scoped to `/api`.
- Every private route checks ownership on the server; other users' ids return 404. State-changing routes require a CSRF token and a trusted Origin. `tests/test_security_audit.py` walks the live route table so a new endpoint without these checks fails CI.
- Users can change their password (other sessions are signed out), review and revoke sessions, export their data, and delete their workspace or account.
- Unexpected errors return JSON with a request ID and never leak internals; responses carry `nosniff`, `DENY` framing and `no-store` caching headers; HSTS in production.
- Legacy records without an owner remain unowned and are never exposed.

**Still open (be aware before production):** there is no multi-user organisation/advisor collaboration; backups depend on your database host (see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)).

## 🧪 Tests

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests -q
Set-Location .\frontend
npm test
npm run build
```

## 🚀 Deploy

Full production, migration and backup instructions: **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)**.

There is no public production deployment yet. The project is deployed in two parts:

| Part | Where | Status |
| --- | --- | --- |
| React frontend (`frontend/`) | Netlify, configured by [`netlify.toml`](netlify.toml) | Ready to connect |
| FastAPI backend (`backend/`) + PostgreSQL | **Separate hosting required.** Netlify does not run Python servers. Planned: Render at `api.thestartupvaluation.com`, Supabase PostgreSQL | Not deployed yet |

### Netlify frontend

[`netlify.toml`](netlify.toml) builds the app from `frontend/` with Node 20, publishes
`frontend/dist`, adds the security headers, and sends every page path to `index.html`
so React Router deep links and refreshes work. It does **not** forward `/api` anywhere:
requests to `/api` on the Netlify site get a 404.

The production API address is already set in `netlify.toml`:

- `[context.production.environment]` sets `VITE_API_BASE_URL = "https://api.thestartupvaluation.com/api"`
  for production builds only (read at build time; not a secret). Deploy previews and branch
  deploys get no API address, so they never call the production API.
- The `Content-Security-Policy` allows `connect-src 'self' https://api.thestartupvaluation.com`;
  without it the browser blocks every API call.

Steps:

1. Deploy the backend first (next section) at `https://api.thestartupvaluation.com`.
2. On the backend, set `CORS_ORIGINS=https://thestartupvaluation.com,https://www.thestartupvaluation.com`
   and `APP_BASE_URL=https://thestartupvaluation.com`.
3. Connect the GitHub repository in Netlify (or deploy with the Netlify CLI) only when the
   backend is live. With a Git-connected site, every push to `main` deploys.
4. If the API address ever changes, update both `VITE_API_BASE_URL` and `connect-src` in
   `netlify.toml`.

**Use a subdomain of the frontend's domain for the API** (for example `<your-domain>` for the
site and `api.<your-domain>` for the backend). The session cookie is `SameSite=Strict`, so
the browser only sends it to an API on the same site; an API on an unrelated domain (such as
a default `*.onrender.com` or `*.vercel.app` address) cannot keep users signed in.

### Backend hosting

The backend is a standard ASGI app (`backend/main.py`), started from the `backend/` folder with
`uvicorn main:app --host 0.0.0.0 --port $PORT`. It needs:

- Python 3.12 and `pip install -r requirements.txt`
- a hosted PostgreSQL database (SQLite is for local development only)
- `alembic -c alembic.ini upgrade head` from the repository root before the first start
- the environment variables below, set in the host's dashboard, never committed

The repository also contains a single-project Vercel setup ([`vercel.json`](vercel.json) +
[`api/index.py`](api/index.py)) that serves the frontend and the API from one origin, if you
prefer that instead of Netlify.

### Environment variables (backend)

| Variable | Example | Notes |
| --- | --- | --- |
| `ENVIRONMENT` | `production` | Required. Enables secure cookies and HSTS. |
| `DEBUG` | `false` | Required. Production refuses to boot with debug on. |
| `DATABASE_URL` | `postgresql://user:pass@host:5432/postgres` | Hosted Postgres URL. `postgres://` and `postgresql+asyncpg://` are normalised automatically. |
| `CORS_ORIGINS` | `https://<your-domain>` | Comma-separated, explicit HTTPS origins of the frontend. |
| `APP_BASE_URL` | `https://<your-domain>` | Public address of the frontend, used in email links. |

The complete list (email, Sentry, client IP, rate limits) is in
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). Run
`python backend/scripts/check_production_config.py --env-file <file>` before the first deploy;
it prints no secrets. SQLite remains the default when `DATABASE_URL` is unset, which keeps
local development and the test suite unchanged.

### Verify the deployment

```sh
curl -i https://<your-backend>/api/health
curl -i https://<your-domain>/app/reports      # 200: SPA routing works on Netlify
```

- `GET /api/health` returns `{"status": "ok", ...}` when the backend is live.
- Register an account in the UI, run a valuation, and confirm it appears in **Reports** —
  that round trip proves frontend → backend → PostgreSQL are all connected.

## License

No license has been specified. Public repository visibility does not grant permission to reuse, distribute, or modify this project.
