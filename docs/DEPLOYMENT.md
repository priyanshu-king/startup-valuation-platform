# Deployment, operations and recovery

This guide covers running Startup Valuation in production. Read it fully before
storing real founder data.

## 1. Architecture

| Part | What it is | Where it runs |
| --- | --- | --- |
| Frontend | React + Vite static build (`frontend/dist`) | Any static host / CDN |
| API | FastAPI app (`backend/main.py`), ASGI | Vercel Python function (`api/index.py`), or any server running `uvicorn` |
| Database | SQLAlchemy async; PostgreSQL in production, SQLite locally | Hosted Postgres (Supabase, Neon, Railway, RDS…) |

The browser always calls `/api/...`. In the committed configuration the
frontend and API share one domain (Vercel), so no cross-origin setup is needed.

## 2. Environment variables

Backend (set in the host's environment settings — never commit them):

| Variable | Required in production | Example | Notes |
| --- | --- | --- | --- |
| `ENVIRONMENT` | Yes | `production` | Enables Secure cookies and HSTS. |
| `DEBUG` | Yes | `false` | The app refuses to start with `DEBUG=true` in production. |
| `DATABASE_URL` | Yes | `postgresql://user:pass@host:5432/db` | `postgres://` is normalised to asyncpg. SSL is required automatically for non-local hosts. |
| `CORS_ORIGINS` | Yes | `https://your-app.vercel.app,https://www.example.com` | Explicit `https://` origins only; no `*`. Include every domain that serves the frontend. |
| `SESSION_MAX_AGE_DAYS` | No | `14` | 1–30. |
| `EMAIL_PROVIDER` | Yes | `resend` | Production refuses anything else. Development default `log` writes the link to the API log and sends nothing. |
| `RESEND_API_KEY` | Yes (secret) | `re_…` | Resend API key. Host environment settings only; never in the repository or the frontend. Never logged. |
| `EMAIL_FROM` | Yes | `Startup Valuation <no-reply@mail.thestartupvaluation.com>` | A sender on a domain verified in Resend (production: the `mail.thestartupvaluation.com` subdomain). |
| `EMAIL_REPLY_TO` | No | `support@yourdomain.com` | |
| `ADMIN_NOTIFICATION_EMAIL` | No | `admin@example.com` | One plain address. When set, it receives a notice for each new registration and each verified email address: user ID, name, email, registration time and verification status — never passwords, hashes, tokens, links or session data. Empty switches the notices off. |
| `ADMIN_NOTIFICATIONS_PER_HOUR` | No | `20` | 1–200. Cap per notice kind (registration, verification). Extra notices are skipped and logged with the user ID only; users are never affected. |
| `APP_BASE_URL` | Yes | `https://your-app.vercel.app` | Public HTTPS address of the web app; verification and reset links point here. |
| `CLIENT_IP_HEADER` | Yes (or `TRUSTED_PROXY_COUNT`) | `x-forwarded-for` on Vercel | Header the hosting proxy sets to the visitor's IP. Vercel overwrites `X-Forwarded-For`, so it cannot be spoofed there. |
| `TRUSTED_PROXY_COUNT` | Alternative | `1` | For hosts whose proxies append to `X-Forwarded-For`: the IP is read that many entries from the right. |
| `MIGRATION_DATABASE_URL` | Yes (secret) | Supabase session pooler `…:5432/postgres` | Used by Alembic and `pg_dump` (see section 10). |
| `DATABASE_SSL_MODE`, `DATABASE_SSL_ROOT_CERT` | No | `require` / `verify-full` + CA file | TLS for hosted PostgreSQL. |
| `SENTRY_DSN` | Recommended (secret) | `https://…ingest.sentry.io/…` | Error reporting; off when empty. |
| `SENTRY_ENVIRONMENT`, `SENTRY_RELEASE`, `SENTRY_TRACES_SAMPLE_RATE` | No | `production`, commit SHA, `0` | |
| `HEALTH_DB_TIMEOUT_SECONDS`, `LOG_LEVEL` | No | `3`, `INFO` | |
| `EMAIL_VERIFICATION_REQUIRED` | No | unset | Unset = required in production. Production refuses `false`. |
| `PASSWORD_RESET_TOKEN_MINUTES` | No | `30` | 30–60. |
| `EMAIL_VERIFICATION_TOKEN_HOURS` | No | `24` | 1–72. |
| `LOGIN_FAILURES_PER_ACCOUNT`, `LOGIN_FAILURE_WINDOW_MINUTES` | No | `10`, `15` | Per-address sign-in throttle. |
| `APP_NAME`, `APP_VERSION` | No | | Shown in API docs and logs. |

Frontend (build-time, public — no secrets):

| Variable | When | Notes |
| --- | --- | --- |
| `VITE_API_BASE_URL` | Only for split domains | e.g. `https://api.example.com/api`. Leave unset for same-domain or proxied setups. Localhost values are ignored on deployed sites. |
| `VITE_API_PROXY_TARGET` | Local dev only | Where `npm run dev` proxies `/api`. |

AI provider keys in `.env.example` are **not used**; no AI service is required.

## 3. Database migrations

The API creates missing tables and adds missing nullable columns at startup
(additive only — it never drops or rewrites data). Alembic is still the
recommended, auditable way to evolve production schemas:

```bash
# 1. Back up first (see section 6).
# 2. From backend/, with DATABASE_URL pointing at the target database:
cd backend
python -m alembic -c ../alembic.ini upgrade head
python -m alembic -c ../alembic.ini current      # expect 20261215_01 (head)
```

If the database was created by the app before Alembic was ever run (your local
`backend/data/startup_valuation.db` is in this state — it has no `alembic_version`
table), every revision is idempotent, so a plain `upgrade head` works. Phase 3D
checked this on a copy of the local database: all six revisions ran, `current`
showed `20261213_04 (head)` and no existing row changed. It was **not** run on the
live file; take a backup first (section 6) if you run it. If the app has already self-healed
the schema you may instead mark the baseline and then upgrade:

```bash
python -m alembic -c ../alembic.ini stamp 20261028_01
python -m alembic -c ../alembic.ini upgrade head
```

Records created before accounts existed keep `owner_id = NULL`. They are never
shown to any user and ownership is never guessed. Assign them manually only after
verifying who owns them.

## 4. Deploying on Vercel (committed configuration)

1. Create a hosted PostgreSQL database and copy its connection URL (use the
   pooled / "transaction" URL on Supabase).
2. In Vercel: **Add New → Project**, import the repository, keep the root
   directory. `vercel.json` already sets install/build/output commands, the
   `/api/*` → Python function rewrite and the SPA fallback.
3. Add the environment variables from section 2 for Production (and Preview if used).
4. Deploy. Then run migrations once against the production database (section 3)
   from your machine or a CI job.
5. Verify:
   ```bash
   curl -i https://YOUR-DOMAIN/api/health          # {"status":"ok",...}
   curl -i https://YOUR-DOMAIN/app/reports          # 200 (SPA refresh works)
   ```
   Then register a test account, run a valuation, save a runway scenario,
   download a PDF, and delete the test account from Settings.

**Netlify (frontend only):** `netlify.toml` builds and publishes the frontend; it does
not forward `/api` anywhere (`/api/*` on the Netlify site returns 404). The backend is
hosted separately (planned: Render at `api.thestartupvaluation.com`). `netlify.toml` sets
`VITE_API_BASE_URL=https://api.thestartupvaluation.com/api` for production builds only and
allows that origin in the CSP `connect-src`. The backend's `CORS_ORIGINS` must list
`https://thestartupvaluation.com,https://www.thestartupvaluation.com` and `APP_BASE_URL` must be
`https://thestartupvaluation.com`. Keep the API on a subdomain of the site's domain: the session
cookie is `SameSite=Strict`.

### Deployment configuration files (kept as they are)

| File | Used by | What it does |
| --- | --- | --- |
| `vercel.json` (repository root) | Vercel project with the **repository root** as root directory — the full app | Installs and builds the frontend (`npm --prefix frontend ci` / `run build`), serves `frontend/dist`, runs the API as the Python function `api/index.py` (1024 MB, 60 s), rewrites `/api/*` to it and everything else to `index.html`. |
| `frontend/vercel.json` | A Vercel project whose root directory is `frontend/` — **static frontend only** | `npm ci && npm run build`, output `dist`, framework `vite`, region `iad1`. It has no API: such a project needs `VITE_API_BASE_URL` pointing at an API deployed elsewhere, and that origin in the API's `CORS_ORIGINS`. |
| `netlify.toml` | Netlify, base directory `frontend` — **static frontend only** | Builds the frontend (Node 20), publishes `dist`, answers `/api/*` with 404 (no proxy to any other domain), SPA fallback to `index.html`, security headers. Production builds use `VITE_API_BASE_URL=https://api.thestartupvaluation.com/api`; that origin is allowed in the CSP `connect-src`. |
| `api/index.py` | Vercel Python runtime | Imports the FastAPI app from `backend/main.py`. |
| `.vercelignore` | Vercel | Keeps local data and tooling out of the upload. |

Use the root `vercel.json` for the normal one-domain deployment. Only one of the
three frontend options needs to be live; nothing is deployed by the repository
itself.

## 5. Deploying on a server instead (Render, Railway, VM)

```bash
pip install -r requirements.txt
cd backend && python -m alembic -c ../alembic.ini upgrade head
uvicorn main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips="*"
```

Build the frontend with `npm --prefix frontend ci && npm --prefix frontend run build`
and serve `frontend/dist` with an SPA fallback to `index.html`, reverse-proxying
`/api` to uvicorn on the same domain. Terminate HTTPS at the proxy. SQLite is
acceptable only on a single server with a persistent, backed-up disk.

## 6. Backups and recovery

**What to back up:** the database only. PDFs are generated on demand from saved
data; there are no uploaded files on disk (profile photos are stored in the database).

PostgreSQL — use `backend/scripts/pg_backup.py` (Phase 4B). It reads connection
strings from environment variables (never from the command line), dumps only the
application's `public` schema, writes a manifest (SHA-256, row counts, migration),
and refuses unsafe restores:

```bash
cd backend
# 1. Back up through a SESSION connection (Supabase session pooler :5432 or direct) — never :6543
python scripts/pg_backup.py backup --out ../../startup-valuation-backups/prod-2026-12-15.dump --source-env MIGRATION_DATABASE_URL
# 2. Restore into a SEPARATE, EMPTY database (refuses the app's own database and non-empty targets)
python scripts/pg_backup.py restore --file ../../startup-valuation-backups/prod-2026-12-15.dump --target-env RESTORE_DATABASE_URL
# 3. Verify: checksum, schema vs. this build, row counts, migration, and the real API on the copy
python scripts/pg_backup.py verify --file ../../startup-valuation-backups/prod-2026-12-15.dump --target-env RESTORE_DATABASE_URL --app-check
```

The dump and manifest are created with owner-only permissions; they contain every
user's data, so store them encrypted and off-site, never in the repository.
`pg_dump` must be the same major version as the server or newer.

**Recovery procedure (production incident):**

1. Stop writes: set the Vercel deployment to maintenance or roll back to the last good build.
2. Choose the restore point: Supabase daily backup / PITR (dashboard), or the latest verified dump.
3. Restore into a NEW Supabase project (never over the damaged one), then run
   `pg_backup.py verify --app-check` against it.
4. Run `alembic current` — it must show the head the deployed build expects
   (`/api/health/ready` reports both).
5. Point `DATABASE_URL` / `MIGRATION_DATABASE_URL` at the new project in Vercel, redeploy,
   and check `/api/health/ready` returns 200.
6. Keep the damaged project read-only until you have compared it; note the data-loss
   window (time of the backup → time of the incident) for affected users.

Managed providers (Supabase, Neon, RDS) also offer automated backups and
point-in-time recovery — enable them, and state their retention period in your
privacy notice.

SQLite (local or single server):

```bash
sqlite3 backend/data/startup_valuation.db ".backup 'backup-$(date +%F).db'"
```

`.backup` is safe while the API runs; never copy the raw file mid-write.
Without the sqlite3 CLI (for example on Windows), the bundled script does the same
online backup and then verifies the copy:

```bash
cd backend
python scripts/verify_backup.py backup data/startup_valuation.db ../../startup-valuation-backups/db-2026-12-14.db
python scripts/verify_backup.py check  ../../startup-valuation-backups/db-2026-12-14.db   # restore drill
```

It never modifies the source or overwrites an existing backup, and reports
`integrity_check`, per-table row counts against the source, and whether the
application's models can read every table of a restored copy (exit code 0 = usable).

**Test restores** at least monthly: `staging-check.bat` (Phase 4B) runs backup → restore →
verify against the staging projects; for production, restore the latest dump into a
scratch project and run `pg_backup.py verify --app-check`.

**Account deletion and backups:** deleting an account removes it from the live
database immediately; copies inside backups expire with the backup retention window.

## 7. PostgreSQL compatibility (checked in Phase 3D)

Run against a local PostgreSQL 16.15 server:

- `alembic upgrade head` on an empty database ran all six revisions; the resulting
  schema matches the application's models exactly (no missing table or column).
- The API's startup schema check (`ensure_schema`) ran cleanly on that database.
- The API test suite (everything using the shared test client) passed against it:
  `TEST_DATABASE_URL=postgresql://user@localhost:5432/test python -m pytest -q`.
  A few older test modules build their own SQLite engine and still run on SQLite.

Not checked here: a hosted provider's pooler (e.g. Supabase transaction mode),
network latency and SSL certificates — check those on a staging project first.

## 8. Production checklist

- [ ] `ENVIRONMENT=production`, `DEBUG=false`, explicit HTTPS `CORS_ORIGINS`
- [ ] Hosted PostgreSQL with TLS, automated backups enabled, a restore tested
- [ ] `alembic upgrade head` run; `alembic current` shows head
- [ ] HTTPS everywhere (automatic on Vercel/Netlify)
- [ ] `/api/health` monitored; error logs (they include a request ID) retained — unhandled
      errors are logged with method, path and request ID and the client gets a generic message
- [ ] Session cookie is HttpOnly, SameSite=Strict and Secure (automatic when `ENVIRONMENT=production`)
- [ ] Every state-changing request needs the CSRF token and a trusted origin (enforced for all routes;
      `tests/test_security_audit.py` fails if a new route forgets it)
- [ ] Backups verified with `scripts/verify_backup.py check` (SQLite) or a `pg_restore` drill (PostgreSQL)
- [ ] Payments stay disabled until explicitly approved (no payment provider is configured)
- [ ] Privacy notice and terms reviewed for your jurisdiction
- [ ] Resend domain verified; `EMAIL_PROVIDER=resend`, `RESEND_API_KEY`, `EMAIL_FROM`, `APP_BASE_URL` set
- [ ] `CLIENT_IP_HEADER` (Vercel: `x-forwarded-for`) or `TRUSTED_PROXY_COUNT` set — the API refuses to start without one
- [ ] Test a real verification email and a real password reset on staging before launch
- [ ] Daily `python scripts/cleanup_expired.py --apply` (or rely on the opportunistic purge after sign-ins)
- [ ] Netlify frontend: `VITE_API_BASE_URL` set to the API you host, CSP `connect-src` includes it,
      and no `/api` proxy is added back (a proxy would make all visitors share rate-limit buckets)

## 8a. Client IP behind Render and Cloudflare

Rate limits (login, registration, password reset) need the visitor's real IP address.

- **Use `CLIENT_IP_HEADER=cf-connecting-ip` on Render.** Render sends all inbound traffic to web
  services through Cloudflare. Cloudflare sets `CF-Connecting-IP` to the address that connected
  to it, and refuses (HTTP 403, error 1000) any request that arrives with its own
  `CF-Connecting-IP` header, so a visitor cannot choose the value.
- **Do not use `X-Forwarded-For` on Render.** Render keeps a client-supplied value and only
  appends to it, so the left-most entry can be forged; `TRUSTED_PROXY_COUNT` is fragile because
  the number of proxies is not documented.
- **Paths that do not pass through Cloudflare** must not be able to reach the API:
  - Render's *private network* (other services in the same Render workspace and region) reaches
    the service directly, without Cloudflare. Do not run untrusted code in that workspace, and do
    not create other services there that forward visitor traffic to the API.
  - If you later put your **own** Cloudflare zone in front of Render (Orange-to-Orange), keep the
    DNS record proxied, and keep `cf-connecting-ip`.
- **Cloudflare Workers** calling the API from another Cloudflare zone all arrive with Cloudflare's
  fixed Worker address as `CF-Connecting-IP`; they share one rate-limit bucket and cannot pick an
  IP. No action needed.
- When the header is missing (for example Render's own health checks), the API falls back to the
  socket address. That is Render's internal proxy, a single shared bucket, so it can only make
  limits stricter, never looser.

**Verify after the first deploy** (no secrets needed; run from your PC):

```bash
# 1. A forged CF-Connecting-IP must be refused by Cloudflare (expect 403, "error code: 1000")
curl -s -o /dev/null -w "%{http_code}\n" -H "CF-Connecting-IP: 1.2.3.4" https://api.thestartupvaluation.com/api/health
curl -s -o /dev/null -w "%{http_code}\n" -H "CF-Connecting-IP: 1.2.3.4" https://<service>.onrender.com/api/health
# 2. Forged X-Forwarded-For / True-Client-IP must not reset the login limit:
#    6 failed logins with a different forged value each time -> the 6th answers 429.
```

If check 1 ever answers 200, treat it as a launch blocker: a forged address could then dodge the
per-IP limits (the per-account login lock still applies). Do not launch until the cause is known.
Removing `CLIENT_IP_HEADER` is not an option: production refuses to start without a client-IP setting.

## 9. Account security (Phase 4A)

**Email verification.** New accounts get a verification link (valid 24 hours,
single use). In production an account cannot sign in until its address is
confirmed, registering an existing address gives the same answer as a new one
(the owner receives a "you already have an account" notice instead), and
sessions of unverified accounts are refused. Accounts that existed before
Phase 4A have `email_verified_at = NULL`; in development they keep working.

**Password reset.** `POST /api/auth/password-reset/request` always answers the
same way. The link (`/reset-password#token=…`) carries a 256-bit token in the
URL fragment, so it never reaches server logs; the database stores only its
SHA-256 hash. It expires after `PASSWORD_RESET_TOKEN_MINUTES` (30), works once,
and a newer link or a password change retires older ones. Using it sets the new
password, confirms the address and signs out every device.

**Rate limits** (stored in `rate_limit_buckets`, shared by all instances):

| Action | Limit |
| --- | --- |
| Sign in, register | 5 per minute per IP |
| Failed sign-ins for one address (any IP) | 10 per 15 minutes, then a pause until the window ends |
| Reset / verification emails for one address | 3 per hour (requests beyond that still get the same answer) |
| Reset or verification request | 5 per minute per IP |
| Reset or verification confirm | 10 per minute per IP |
| Password change, account deletion | 5 per minute per IP |

**Content-Security-Policy.** API responses send
`default-src 'none'; frame-ancestors 'none'`. The web app's policy is set in
`vercel.json` (and `netlify.toml`): scripts only from the app itself, styles
from the app and Google Fonts, no framing.

**Cleanup.** `python scripts/cleanup_expired.py` counts expired sessions, dead
email tokens and ended rate-limit windows; `--apply` removes them. Users and
workspace data are never touched. The API also runs this at most every ten
minutes per instance after a successful sign-in.

## 10. Supabase, monitoring and staging (Phase 4B)

### Supabase connection layout

| Purpose | Variable | Supabase connection | Why |
| --- | --- | --- | --- |
| The API (Vercel functions) | `DATABASE_URL` | Transaction pooler, port **6543** | Serverless functions open many short connections; the pooler shares a few. The app disables asyncpg statement caching and gives every prepared statement a unique name, which transaction pooling requires. |
| Alembic migrations, `pg_dump` | `MIGRATION_DATABASE_URL` | Session pooler, port **5432** (or the direct connection) | Both need one session for the whole run; they do not work through a transaction pooler (the backup script refuses port 6543). |
| TLS | `DATABASE_SSL_MODE` | `require` (default) or `verify-full` + `DATABASE_SSL_ROOT_CERT` | `verify-full` also checks Supabase's certificate (download the CA certificate from the dashboard). |

Use the database password only in these variables. Supabase's API keys
(`anon`, `service_role`) are **not** used by this app and should not be added.
Run migrations before deploying a new build:
`MIGRATION_DATABASE_URL=… python -m alembic -c ../alembic.ini upgrade head`.

### Health checks and uptime monitoring

| Endpoint | Meaning | Use |
| --- | --- | --- |
| `GET /api/health` | The API process answers (no database access) | Liveness |
| `GET /api/health/ready` | Database answers within `HEALTH_DB_TIMEOUT_SECONDS` (3 s) and has every table and column this build needs; 200 or 503 | Uptime monitor |

`/api/health/ready` returns only status words (`ok`, `unreachable`, `timeout`,
`incomplete`), latency, and the current/expected Alembic revision; missing table
names go to the server log only. Uptime monitoring requirements:

- Check `https://<your-domain>/api/health/ready` every 5 minutes from at least two regions;
  alert after 2 consecutive failures (any non-200 or > 10 s).
- Alert by email and phone push to whoever is on call; also alert on TLS-certificate expiry.
- Free tiers of UptimeRobot or Better Stack meet this; note that a cold Vercel function can
  add 1–3 s to the first check after idle periods.
- Note that Supabase **Free** projects pause after a week without activity — production must be on Pro.

### Error monitoring (Sentry)

Set `SENTRY_DSN` (secret), `SENTRY_ENVIRONMENT` (`production`/`staging`) and
optionally `SENTRY_RELEASE` (git commit). Without a DSN nothing is sent.
Unhandled errors are reported once each, tagged with the request ID and route.
Before an event leaves the server it is scrubbed: no cookies, Authorization or
CSRF headers, request bodies, query strings, local variables, user email or IP
(only the numeric account id). Performance tracing is off
(`SENTRY_TRACES_SAMPLE_RATE=0`). The Sentry Developer plan (free, one user)
is enough to start.

### Request IDs and logs

Every response carries `X-Request-ID`; every log line written while handling that
request includes `[req=<id>]`, and the 500 error message shown to users includes
the same ID — ask users for it when they report a problem. A caller-supplied ID is
accepted only if it is 6–64 plain characters (prevents log injection). Requests
that fail with 5xx or take over 3 s are logged with method, path (no query
string), status and duration. Vercel keeps function logs for a limited time;
use a log drain if you need longer retention.

### Email (Resend)

1. Add and verify a sending domain you own in Resend (SPF and DKIM DNS records;
   add a DMARC record too). Resend's shared test domain can only send to your own
   Resend address, so it is not usable for real users.
2. Create an API key with **Sending access** only, restricted to that domain.
3. Set `RESEND_API_KEY`, `EMAIL_FROM` (`Startup Valuation <no-reply@mail.thestartupvaluation.com>`),
   `APP_BASE_URL` (the public HTTPS site) on the API host.
4. Optional admin notices: set `ADMIN_NOTIFICATION_EMAIL` (production:
   `admin@example.com`). Registration notices are sent after the response, so a
   Resend failure or outage never affects sign-up; it is logged by error type only.

### Vercel configuration review

- `vercel.json`: one project serves the built frontend and the API function
  (`api/index.py`, 1024 MB, 60 s); `/api/*` is rewritten to the function; the web
  app's CSP and security headers apply to everything except `/api/*` (the API sets
  its own). No change needed.
- **Function region:** set the project's function region to the one closest to the
  Supabase region (for example Supabase Mumbai `ap-south-1` → Vercel `bom1`); every
  query crosses this link.
- **Environment scopes:** Production variables point at the production Supabase
  project; Preview deployments must point at **staging** (or have no database), never
  at production data.
- Run `python backend/scripts/check_production_config.py --env-file <file>` with the
  values you will enter in Vercel before the first deploy; add `--connect` to test
  the database (read-only) and `--send-test-event` for Sentry. It prints no secrets.
- `netlify.toml` serves the frontend only; the API is hosted separately (see above).

### Staging (Phase 4B)

Two free Supabase projects: `startup-valuation-staging` (the staging database)
and `startup-valuation-restore-check` (restore target and test-suite scratch
database). Fill in `backend/.env.staging` from `backend/staging.env.example`, then:

- `staging-check.bat` — config check, migrations, pooler readiness, synthetic QA
  account, backup → restore → verify (with the API signing in on the copy), the full
  test suite on staging PostgreSQL, real verification and reset emails, Sentry test
  events. Writes a report without secrets to `startup-valuation-backups/staging/`.
- `start-staging.bat` — runs the site at `http://localhost:5174` against staging so
  the email links can be clicked; then `staging-check.bat email-status`.

