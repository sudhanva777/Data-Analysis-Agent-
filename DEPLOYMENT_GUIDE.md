# Deployment and container verification

## Scope of verification

Docker Compose validated an isolated copy of the project configuration with a disposable backend environment file. The local Docker CLI could not connect to the Windows Docker Engine pipe. Image builds, startup and container inspection stopped there. No service was deployed.

The entrypoint passed a shell syntax check. A static check found all 29 local Dockerfile copy inputs, parsed the Render and Supervisor settings, and matched both Nginx location patterns against 38 FastAPI route declarations. Six frontend paths remained available for the SPA. Running Nginx, HTTPS cookies and volume persistence still need verification on a working host.

## Local Compose

1. Start Docker Desktop with Linux containers. Confirm `docker version` reports a server. Stop the Windows development launcher before Compose because both use host port 8000.
2. Use a dedicated test branch and follow [DATABASE_SETUP.md](DATABASE_SETUP.md). Apply only reviewed, authorized migrations from the source checkout. Neither image runs migrations. The backend container needs a database reachable from its own network. Inside a container, loopback addresses point back to that container.
3. Set up the backend `.env` privately. Use a unique local signing key, a correctly encoded PostgreSQL URL and `COOKIE_SECURE=false` for loopback HTTP. Keep Groq disabled until synthetic provider tests are approved. The backend uses Compose's `env_file`. Ensure the values and quoting are compatible with Compose and the Python loader. Avoid unescaped interpolation characters. Never supply credentials as Docker build arguments or frontend environment variables.
4. Run these commands from the project root. A populated `.env` is required at runtime. Keep the output of any command showing environment values private.

```powershell
docker compose config --quiet
docker compose build
docker compose up -d
docker compose ps
docker compose exec frontend nginx -t
Invoke-RestMethod http://127.0.0.1:3000/api/health
Invoke-RestMethod http://127.0.0.1:3000/api/ready
Invoke-RestMethod http://127.0.0.1:8000/api/ready
```

The backend runs Uvicorn on port 8000 using the `compose-api` build target. Frontend Nginx starts after backend readiness. If startup stalls, inspect the backend status first. Liveness can stay healthy during a PostgreSQL outage. Readiness must report HTTP 503 until the database and migration head are available.

Open http://127.0.0.1:3000/register. Register a disposable account, reload the dashboard and verify the HttpOnly cookie in the browser without copying its value. Upload the synthetic examples from [START_HERE.md](START_HERE.md), ask a question and open a chart. Test unauthorized access in a private browser window. Restart both services with `docker compose restart` and verify persistence after readiness returns. Confirm logout, sign in as a second account and verify private data isolation. Stop with `docker compose stop`. Preserve the existing project name and named volumes `qa_data`, `qa_outputs` and `qa_logs` through upgrades. Back them up consistently with PostgreSQL. Avoid volume removal commands.

Both host ports bind to loopback. The frontend forwards the original host and path, including the port and API prefix. It replaces client-supplied forwarding information with its immediate peer address. Uvicorn trusts the fixed internal frontend address on the Compose bridge. If the subnet conflicts, update the bridge, frontend address and `FORWARDED_ALLOW_IPS` together. Never trust every peer. Restart the frontend if the backend container is recreated at a different IP. Inspect logs locally and redact request paths, account details, dataset names, cookies, URLs and credentials before sharing evidence.

## Combined runtime and Render

The final Dockerfile stage builds the SPA, Nginx, Supervisor and Uvicorn in one image. It uses the host's `PORT` value, defaulting to 80 internally. Reserve 8000 for the private Uvicorn listener. To verify the combined stage locally after the Compose test, use dedicated test storage and a disposable environment file.

```powershell
docker build --target runtime -t qa-da-agent:local .
docker run --rm --name qa-da-agent-runtime-check -p 127.0.0.1:8080:80 --env-file .env qa-da-agent:local
```

Use a second terminal to check `docker exec qa-da-agent-runtime-check nginx -t`, http://127.0.0.1:8080/api/ready and browser navigation at that origin. Use only disposable files here. This temporary container has no persistent volume mounts.

The Render blueprint disables automatic deployment, configures secure cookies and uses `/api/ready`. It does not provision persistent storage. Before any separately authorized staging deployment, arrange durable backups and storage for `/app/data`, `/app/outputs` and `/app/logs` writable by the app user (UID 1000). Verify the host's storage layout supports all three paths. Current SQLite histories and rate counters require a single host with reliable filesystem locking. Multi-host scaling requires shared storage and rate limiting.

Keep signing, database and provider secrets in backend secret settings. Use HTTPS and `COOKIE_SECURE=true`. Keep `ALLOWED_ORIGINS` empty for same-origin service, `VITE_API_BASE_URL` unset and interactive documentation disabled. Confirm Secure, HttpOnly and SameSite attributes, session revocation and service recovery on staging. Never record cookie values. If another platform proxy sits ahead of Nginx, its address may aggregate requests from many clients. Configure edge throttling and validate the actual trusted proxy chain before public traffic. Verify unauthenticated and cross-account access is denied for both API and output routes.

Groq can receive column names, sample data, questions and summaries. Use only approved synthetic inputs and a valid model for verification. Check [REMAINING_ISSUES.md](REMAINING_ISSUES.md) before any rollout.
