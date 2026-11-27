# Known Issues and Limitations

Severity: **S1** blocks use for its stated purpose · **S2** material gap · **S3** cosmetic or limited.

**Last reviewed:** 2026-11-28, against the build that was pushed to
`github.com/fresherscomputersc-hash/Vega` (commit `c49865c`).

This list is deliberately short. The previous revision carried 21 entries, most of which described
capabilities that no longer exist — connectors, an analytics dashboard, an AI assistant, entity
resolution, PostGIS proximity search, a 1,000,000-row scale benchmark. They were removed with those
capabilities rather than kept as claims. What remains is what a reader can actually hit.

| ID | Sev | Issue | Impact | Workaround / next step |
| --- | --- | --- | --- | --- |
| KI-01 | S2 | No OIDC/SAML identity provider. Local passwords only. | Institutional SSO, group sync and central de-provisioning are impossible; accounts are managed by hand. | Federation (Keycloak/ADFS/Azure AD) is the work item. Local auth is adequate for a demonstrator. |
| KI-05 | S2 | No server-side token revocation or refresh rotation. | A stolen JWT stays valid until it expires (8 h default). Logout only clears the client token. | Add a denylist keyed by `jti`, and rotate refresh tokens. |
| KI-08 | S2 | No frontend unit or component tests. | UI logic is covered only by the 39-check browser suite, which is end-to-end and slow. | Add Vitest component tests for the replay scrubber, the citation picker and the report view. |
| KI-13 | S3 | `@app.on_event("startup")` is deprecated in FastAPI. | Warning noise; will break on a future FastAPI major. | Migrate to a lifespan handler. |
| KI-14 | S2 | The compose stack is written but has never been executed. | `docker-compose.yml`, both Dockerfiles and the nginx config are reviewed, not proven. A reader who tries `docker compose up` may be the first to do so. | Run it on a Docker host and record the result. Docker was installed on the authoring machine but no daemon was reachable. |
| KI-15 | S2 | No WORM or immutable export of the audit chain, and no retention job. | A database superuser can delete the entire chain. The chain gives tamper *evidence*, not prevention. | Ship `audit_events` to append-only object storage with object lock. |
| KI-19 | S3 | Login throttling is in-process memory, keyed by client IP. | Does not survive a restart, is per-node, and NAT clusters share one bucket. | Move the counter to Redis and key on (IP, account). Limit is configurable via `LOGIN_MAX_FAILURES_PER_MIN` (default 20/min, failures only). |
| KI-23 | S2 | No live-feed connector. Import is a file upload only. | Cannot be used during an exercise in progress, only after it. | Out of scope by design. A streaming adapter has its own ordering and latency problems. |
| KI-24 | S3 | Import is synchronous in the request path. | A very large exercise file blocks the request. | Capped at 200,000 rows / 25 MB. Move to a worker if that cap is ever raised. |
| KI-26 | S2 | The whole suite runs against SQLite only. No PostgreSQL instance was available. | The migration, the `DateTime`/`JSON` columns and the composite `(track_id, observed_at)` index are unproven on Postgres, which is what `docker-compose.yml` targets. | Run `GOTHAM_TEST_DB_URL="postgresql+psycopg://…" python -m pytest tests -q` and `DATABASE_URL=… alembic upgrade head` against PostgreSQL 17, then record it in `docs/TESTING.md`. |
| KI-27 | S2 | **MFA enforcement is unreachable.** `login` requires a TOTP code when `users.mfa_enabled` is true and audits `auth.mfa_failed` on a bad one, but the enrolment and activation endpoints were removed in the PS-1 cut, `mfa_secret` is never written by any code path, and no test covers it. | The feature cannot be turned on. Worse, its presence implies a control the product does not have. | Either restore `POST /auth/mfa/enroll` and `/activate` with tests, or delete the enforcement branch and the `mfa_*` columns. Deleting is the honest option until someone needs it. |
| KI-28 | S3 | The audit table stores a `purpose` column that no caller ever populates. | The field is always empty. Reading the audit trail, it looks like purpose attribution exists. | Remove the column and the hash input, or wire a purpose through the routes that need one. |
| KI-29 | S3 | `alembic` is not the only path that creates schema: `startup()` calls `Base.metadata.create_all`. | A database can come up with tables that no migration describes, so `alembic upgrade head` and `create_all` can drift. `tests/test_migrations.py` compares the models against the migration, which catches drift in CI but not in a live database. | Drop `create_all` from startup and require `alembic upgrade head`, as the compose file already does. |
| KI-30 | S3 | `docs/PS1_COVERAGE.md`, `docs/TESTING.md` and this file are the only current documents. Seventeen others sit in `archive/docs/`. | A reader who opens `archive/` finds documents naming the product GOTHAM INDIA and citing 61 tests, ABAC redaction and a 1M-row benchmark. `archive/README.md` warns them, but the folder still ships. | Delete `archive/` from the repository and keep it outside version control once the history is no longer needed. |

## Notes on honesty

- **KI-27 is the important one.** A reviewer reading `SECURITY.md` or the user model would reasonably
  conclude MFA is supported. It is not. It was found while rewriting `SECURITY.md`, because the old
  document asserted "MFA implemented and tested" and the test file contains no MFA test.
- KI-26 is stated as a gap rather than an assumption. "It should work on Postgres" is not evidence,
  and the compose file targets Postgres.
- KI-14 exists because a container definition that has never been run is a plan, not a deployment.
- Closing an entry requires an executed test or a recorded run — not a code change that should work.
- Nothing here is a silent failure: each entry is surfaced in the interface, the test suite, or this
  document.
