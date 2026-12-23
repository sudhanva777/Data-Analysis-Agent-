# Release blockers and operational limits

**Release decision — hold production.** No production service or database was changed.

1. **Neon is unconfigured in this workspace.** No endpoint or branch was supplied here. The old DNS failure cannot be reproduced or diagnosed solely from that message. Follow [DATABASE_SETUP.md](DATABASE_SETUP.md) on an authorized disposable branch. Require DNS, TCP, verified TLS, SQLAlchemy, schema and auth smoke checks. Both live Alembic checks and all migrations are pending.
2. **Authenticated end-to-end tests are pending.** The Windows execution policy denied socket access, including loopback. There was no local PostgreSQL listener. A separate checkout owned 8000. Leave it alone or stop it through its own launcher. Run the gated tests on a dedicated local database, including restart, outage and recovery checks in [TEST_RESULTS.md](TEST_RESULTS.md).
3. **Provider access is missing.** Configure a private approved Groq key, confirm model access and run check_groq.py with synthetic data. Only the deterministic Pandas paths and simulated provider errors were verified. See [data sharing](docs/numbers_note.md).
4. **Fresh installation is incomplete.** Restore package registry access, install xlrd and the locked Playwright dependencies, and rerun setup, start and stop on the connected Windows host. CSV and XLSX passed. Legacy XLS was untested.
5. **Containers and public routing require a real host.** Restore Docker Desktop's Linux engine. Test both images, Nginx routing, proxy trust, HTTPS cookies, restart persistence, backups and health checks. Render has no configured durable disk. Do not deploy before resolving storage and proxy topology. See [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md).

## Data and operational precautions

- Unassigned files and historical SQLite records stay outside authenticated workspaces. Establish ownership independently before any separate import. No records were reassigned. The older project notes reported previously shared credentials. Verify their status privately with the owner. No rotation was performed.
- The checked-in migration chain now ends at c68f021d7a02. Earlier databases need review before upgrade. The email index takes a write-blocking lock. Mixed-case conflicts require a separate owner decision.
- Sessions expire after seven days. Successful registration or login prunes expired sessions. There is no idle purge. The auth limiter uses one SQLite file per logs volume. It cannot coordinate independent replicas or distinguish clients when a platform proxy hides the original address.
- Same-name uploads by the same user replace the current file after validation. Deleting a dataset preserves historical answers and charts. History replay is capped at 64 KiB per result. Plan private backups, retention and storage quotas.
- The analysis interpreter restricts syntax and operations, with cooperative timeout checks. Expensive Pandas calls and spreadsheet processing still consume application resources. Set CPU, memory and request limits and load-test untrusted input before exposing the service.
- The source archive excludes private configuration and runtime data. Pattern scanning does not establish that every future deployment or log is free of secrets.
