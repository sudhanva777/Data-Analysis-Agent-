# PostgreSQL setup and recovery

## Select a test database

Use a dedicated, disposable Neon branch with no customer data or a separate local PostgreSQL database. In Neon Connect, confirm the project, branch, running endpoint, database, login role and permitted network. Copy the **pooled** URL into DATABASE_URL and the corresponding **direct** URL into DIRECT_DATABASE_URL in the backend .env. Leave the second value empty to reuse the runtime connection. No host is inferred from a project name.

The two URLs must select the same database, port and endpoint after accounting for the first Neon hostname label's pooler suffix. Different roles are possible. Check both roles' permissions and schema selection. A URL comparison cannot determine if the branch is production. Do not use a production connection for tests.

Use the exact provider URL. If constructing credentials manually, percent-encode special characters in the username and password once. Preserve TLS and channel binding options. PostgreSQL, postgres and postgresql+psycopg2 URLs resolve to the synchronous psycopg2 driver. The effective Neon connection arguments enforce verify-full with a configured sslrootcert, PGSSLROOTCERT or certifi trust bundle. This verifies the certificate chain and hostname as described in the [PostgreSQL TLS documentation](https://www.postgresql.org/docs/current/libpq-ssl.html). Do not relax this on connection failure. Check system time, trust store, network interception and the selected hostname.

The pooled endpoint uses SQLAlchemy NullPool. Direct runtime connections have pre-ping, five slots, five overflow connections and a five-second pool wait per process. Alembic uses NullPool. The connection timeout is five seconds. Configure budgets for your number of workers.

## Configuration precedence

The app resolves .env relative to the project files. Process environment values, even empty ones, take priority. Check names without printing values.

```powershell
Get-ChildItem Env: | Where-Object Name -in 'DATABASE_URL','DIRECT_DATABASE_URL','JWT_SECRET_KEY','GROQ_API_KEY','PGHOSTADDR','PGSERVICE','PGSSLROOTCERT' | Select-Object Name
.\.venv\Scripts\python.exe check_db.py
```

The diagnostics perform DNS lookup, a TCP probe, a read-only SQLAlchemy connection, SELECT 1, client TLS inspection and schema checks. If configured, the direct connection must also succeed and select the same database and schema. No user rows are displayed. The legacy check scripts delegate to this command.

| Result | Next action |
|---|---|
| Exit 1 at configuration | Supply the right backend .env, role, database and encoded URL. Check OS overrides. |
| Exit 1 at DNS | Compare the hostname with the current endpoint in Connect. Confirm that the branch and compute still exist. |
| Exit 1 at TCP | Check local execution policy, outbound firewall, VPN and network allowlists. |
| Exit 1 at connection | Verify role, password encoding, database, trusted CA, TLS and provider availability. |
| Exit 2 | The database answered. Review missing tables, columns, constraints, indexes or revision before migrating. |
| Exit 0 | Proceed with readiness and account checks. |

On the Windows host that runs FastAPI, enter only the hostname from Connect. Repeat for the direct endpoint if applicable.

```powershell
$dbHostName = Read-Host "Database hostname only"
Resolve-DnsName -Name $dbHostName
Test-NetConnection -ComputerName $dbHostName -Port 5432
.\.venv\Scripts\python.exe -c "import socket,sys; print(bool(socket.getaddrinfo(sys.argv[1],5432)))" $dbHostName
```

Use the configured port if different. If Windows resolves the name but an isolated shell cannot reach it, compare their network policies. Check DNS with your network administrator if a known-good endpoint fails only on one network. Never guess an address or pin an IP. This workspace had no configured endpoint, so the earlier name resolution failure could not be attributed to a deleted branch, DNS server, firewall or VPN.

For an explicit local alternative, use pgAdmin to create a dedicated role and an empty database named qa_agent_test on a local PostgreSQL server. Set DATABASE_URL privately for the role, loopback hostname, actual port and database. Leave DIRECT_DATABASE_URL blank. This database is separate from Neon. SQLite only stores application logs, replay data and rate counters.

## Migration review

Inspect the current revision and backups first. An offline SQL preview describes a new database. It skips the online inspections for legacy tables and must never be applied to an existing database.

```powershell
.\.venv\Scripts\python.exe -m alembic heads
.\.venv\Scripts\python.exe -m alembic history
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic upgrade head --sql
```

1. a04400856bd9 creates users or validates a compatible legacy table. The UUID primary key, indexed unique email, display name, bcrypt hash, active flag and timezone-aware creation and update timestamps are required.
2. b52e11fea101 creates or checks auth_sessions. The UUID user_id references users.id with cascade on user deletion. user_id and timezone-aware expires_at are indexed.
3. c68f021d7a02 adds a unique lower(email) index. It locks against writes during the online duplicate check and index creation. Schedule accordingly. Mixed-case conflicts stop migration for manual review without rewriting accounts.

Only on an authorized disposable test database after reviewing the operations, run

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe check_db.py
```

The expected head is c68f021d7a02. Stop on conflicting schema or duplicate records. Never stamp blindly, drop tables or reset data. Alembic autogeneration ignores unrelated tables. Startup never migrates. Health reports liveness. Readiness checks the revision and readable model columns. Run the diagnostic and Alembic comparison for full inspection.

## Optional account smoke test

The next command **writes a synthetic account** through the FastAPI TestClient, checks the committed row and bcrypt verification from a separate physical connection, then checks duplicate rejection, login and logout replay. Normal authentication also cleans expired sessions. The account stays in the disposable database. The flag confirms that this target is approved for these writes. The tool cannot independently identify production.

```powershell
.\.venv\Scripts\python.exe check_auth.py --disposable-test-database
```

See [TEST_RESULTS.md](TEST_RESULTS.md) for real browser checks and the loopback-only automated suite.
