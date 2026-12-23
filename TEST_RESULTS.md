# Verification record

Windows, 23 December 2026. These results describe this checkout. Older runs recorded in the supplied documents were not counted.

## Executed checks

| Check | Actual result |
|---|---|
| Python | 3.14.5 with installed packages. FastAPI 0.136.3, Uvicorn 0.49.0, SQLAlchemy 2.0.52, psycopg2 2.9.12, libpq 18.3, Alembic 1.19.1, bcrypt 5.0.0, Pydantic 2.13.4, Pandas 3.0.3 and openpyxl 3.1.5. |
| python -m pytest -q | **173 passed, 16 skipped**. Twelve gated auth cases, two database session tests and two ownership/expiry tests require disposable loopback PostgreSQL. No failures. |
| python -m compileall | Passed for api.py, src, tests, alembic, launcher, CLI and diagnostics. |
| python -m pip check | No broken installed requirements. A clean install remains blocked. xlrd for legacy XLS was missing and PyPI access was denied. |
| Backend startup | Uvicorn started and shut down on 127.0.0.1 port 18081 with a temporary local PostgreSQL target and a test-only event-loop adaptation. Port 8000 was already bound by a different checkout. No persistent server was left by this run. |
| HTTP semantics | In-process FastAPI returned 200 liveness, 503 readiness during a real denied connection, and 401 for anonymous /api/auth/me. All listed private legacy and API aliases rejected anonymous requests. Tested untrusted origins, browser cookie policy, bcrypt, invalid tokens, exact expiry and 429 recovery. |
| Neon and local PostgreSQL | Workspace has no database URL. check_db.py stops at configuration. With a temporary loopback URL, Python address resolution succeeded and TCP failed with Windows error 10013. No local PostgreSQL service or listener was found. No Neon hostname, SQL login, TLS handshake or database writes were verified. |
| Alembic | heads and history passed. One head c68f021d7a02. Offline upgrade generated the two tables, foreign key and indexes. current and check stopped at missing configuration. No migration applied. |
| Registration smoke tool | check_auth.py refused writes without the confirmation flag. Its preflight stopped for missing configuration. No success path verified. |
| Workspace | In-process API tests supplied two test identities via FastAPI dependency overrides. Cross-owner chart requests, PDF image inclusion, history, queries, deletion and cleaning were denied or isolated. Files with matching names stayed independent. A legacy fixture stayed untouched. This tests authorization after identity resolution. |
| Data | CSV and XLSX read, upload, metadata, profiling, quality, cleaning, insights, result replay, chart PNG, embedded PDF image and deletion passed. CLI separately returned 105500 and wrote its isolated history. A synthetic missing salary was counted and a cleaned copy used 15, preserving the input. |
| Groq | check_groq.py refused to run without a key. The public API hostname resolved separately but an unauthenticated HTTPS probe returned a connection error. Simulated provider timeouts and 429 handling passed. No live response or model entitlement was verified. |
| Frontend | Node 24.16.0 and npm 11.13.0. Frontend npm ci, npm ls --depth=0, npm run build and npm run lint passed. Oxlint checked 45 files with 92 rules and no diagnostics. No type-check script is configured. No matching private keys or database URLs were found in the built assets. |
| Vite | Bound 127.0.0.1 port 5173. Managed Chrome and the shell could not connect to loopback over TCP. |
| Windows launchers | In a separate path with spaces, setup.bat created a virtual environment and private settings, preserved the key on rerun and stopped on dependency installation. run.bat refused missing and unreachable databases. stop.bat returned success. Automated tests verified process identity and termination of a controlled child. A connected start, restart and outage recovery remain open. |
| Docker | Compose config --quiet passed on a disposable configuration. Entry script syntax, COPY inputs, Render YAML, Supervisor and Nginx route matching were checked statically. Build, up -d --no-build and ps stopped at the absent Docker engine pipe. No container, logs, persistent volume or staging rollout was verified. |

## Browser evidence

Playwright 1.57.0 from an available local installation drove real Chrome 159.0.8154.113. The separate tests/ui npm ci could not fetch all locked dependencies. Direct navigation to Vite failed with ERR_NETWORK_ACCESS_DENIED. A temporary test harness passed production build assets and real FastAPI TestClient responses over standard I/O to Chrome. There were no synthetic success responses. This tested browser behavior and ASGI handlers without a live HTTP proxy. No jsdom outcome is counted.

- Passed landing navigation, dashboard and settings redirects, empty login and signup, malformed email, password mismatch, short password, UTF-8 overflow and terms validation. Invalid forms emitted no POST requests.
- Both forms handled actual 503 responses with no session cookie. Retry remained available. Both authentication limits returned 429 and Retry-After within 1 to 60 seconds. The visible retry guidance passed. No unexpected JavaScript or console errors were observed in this scope.
- **Pending** successful signup, saved account, dashboard hydration, refresh, multiple tabs, authenticated uploads and downloads, account switching, revocation and cleanup in a real PostgreSQL-backed browser. The full Playwright script is included. No authenticated browser pass is claimed.

The restricted shell initially denied the default pytest temporary folder. It also blocked the TCP socket pair used internally by Windows asyncio. The successful run used a workspace TEMP directory and a temporary process-local named pipe for asyncio wakeups. This did not change API responses, test assertions, PostgreSQL or external networking. The harness is excluded from the release.

## Numeric checks with local Pandas

| Synthetic question | Observed |
|---|---|
| Total revenue | 105500 |
| Highest revenue | Laptop, 100000 |
| Average salary in IT | 55000 |
| Department means | HR 40000, IT 55000, Sales 45000 |
| Generate a bar chart | Rendered PNG, verified chart rows and PDF image |
| Identify missing values | Zero on complete data and one on the separate incomplete sample |

## Reproduce from PowerShell

Follow [START_HERE.md](START_HERE.md) and [DATABASE_SETUP.md](DATABASE_SETUP.md). The default pytest run sets a process-only signing key, disables Groq and uses a non-routable PostgreSQL test configuration. Keep QA_TEST_DB unset for that run.

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m compileall -q api.py src tests alembic
.\.venv\Scripts\python.exe -m pytest -q
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend run build
```

Only for a dedicated, migrated loopback PostgreSQL test database, start this exact checkout with run.bat. Verify both the service and the tests select that database. The following creates synthetic users, disables a synthetic test account, expires a synthetic session, and exercises throttling. Allow one minute before repeating. Do not use an existing customer database or a local tunnel to production.

```powershell
$env:QA_TEST_DB = '1'
$env:PYTHON = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $env:PYTHON -m pytest -q
Set-Location tests\ui
npm.cmd ci
npx.cmd playwright install chromium
npm.cmd test
Remove-Item Env:QA_TEST_DB
```

To check restart and recovery in a dedicated environment, sign in, upload the two examples, ask a question and keep the browser open. Stop and restart only this checkout. Refresh and verify the original session, files and history. Take only the disposable database offline. Expect liveness 200 and readiness 503. Restore it, wait for readiness 200, check profile and history, then log out and log back in. Do not take a shared service offline.
