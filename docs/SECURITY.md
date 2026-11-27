# Security Architecture and Threat Model

> This document describes controls that **exist in this build**, and the residual risk that remains.
> It is not a certification. No independent audit, penetration test or accreditation has been
> performed. Do not represent this system as compliant with any scheme (CERT-In, DPDP Act,
> ISO 27001) until a qualified reviewer has assessed it against the applicable requirements.

**Scope.** VEGA is an offline after-action-review demonstrator for recorded airspace exercises. It
ingests a file that already exists, replays it, and compiles a reviewed report. It has no live feed,
no outbound network calls, and no model provider. Every control below is stated against that scope.

## 1. Assets

| Asset | Sensitivity | Where it lives |
| --- | --- | --- |
| Exercise observations (track, time, position, label) | High | Relational store |
| Review findings and their citations | High | Relational store |
| Compiled reports | High | Derived at read time, never stored |
| Audit trail | High (integrity) | Relational store |
| Credentials, JWT signing key | Critical | Environment |

There is no document store, no object store, and no model prompt or conversation record in this
build. Those assets were removed with the capabilities that produced them.

## 2. Trust boundaries

1. **Browser ⇄ API** — bearer JWT; HTTPS is expected in deployment (see §6).
2. **API ⇄ database** — credentials from environment; private network in deployment.
3. **Uploaded exercise file** — *untrusted input*, always. Parsed as CSV or JSON, never executed.

There is no boundary 4. The application makes no outbound requests: no connector, no model call, no
webhook.

## 3. Threat model

| ID | Threat | Control in this build | Residual risk |
| --- | --- | --- | --- |
| T1 | Unauthenticated access | JWT required on every product route; `get_current_user` rejects missing, expired and forged tokens. `test_every_product_endpoint_requires_a_token` enumerates the OpenAPI schema and asserts each path refuses an unauthenticated call. | Token theft via XSS if a bug is introduced; no server-side revocation (§4). |
| T2 | Cross-tenant read | `policy.scope_query` filters by `organization_id` at the query layer, not in the UI. Cross-tenant object reads return 404, not 403, so existence is not confirmed. Covered by `test_cross_tenant_cannot_read_exercise` and `test_finding_cannot_cite_another_tenants_observation`. | No PostgreSQL row-level security as defence in depth. |
| T3 | Privilege escalation via role change | `PATCH /admin/users/{id}/role` is `platform_admin`/`org_admin` only; the role is validated against a closed set; every change is audited as `admin.role_change`. | No approval workflow for role grants. |
| T4 | Sensitive field exposure | Response schemas exclude password hashes and MFA secrets. | No field-level classification marking; clearance is enforced at record level only (§5a). |
| T5 | Malicious upload | Extension allow-list (`.csv`, `.json` only), 25 MB cap, parser exceptions converted to a 400 with a readable message, every failure audited as `exercise.import_failed`. | No antivirus or content-disarm scanning before parsing. |
| T6 | SQL injection | SQLAlchemy ORM parameterisation throughout; no string-built SQL from user input. | — |
| T7 | XSS | React auto-escaping; no `dangerouslySetInnerHTML` in application code. | — |
| T8 | Credential brute force | bcrypt hashes; failed-attempt throttle at 20/minute per client IP returning 429. Only *failures* count, so busy periods do not lock out legitimate operators. | In-process state: per-node, lost on restart, shared bucket behind NAT (KI-19). |
| T9 | Audit tampering | Hash-chained rows (§7); `GET /audit/verify` recomputes the chain and reports `broken_at` on any mutated or reordered row. | A database superuser can delete the whole chain. Tamper *evidence*, not tamper prevention (KI-15). |
| T10 | Secret leakage in logs | Structured logs record method, path, status and duration only. | No log-scrubbing stage before central shipping. |
| T11 | Denial of service | 25 MB upload cap, 200,000-row import cap, pagination limits. | No concurrency or load test. |

Rows T9/T10 of the previous revision of this document described prompt injection and AI
cross-tenant leakage. Both threats left with the AI assistant, which is no longer in the product.

## 4. Authentication and session

- **Passwords:** bcrypt with a per-hash salt, never logged, never returned by any endpoint.
- **Tokens:** HS256 JWT, 8-hour default expiry (`ACCESS_TOKEN_EXPIRE_MINUTES`), `sub` = user id.
  Claims carry org and role **for correlation only** — authorisation always re-derives the role from
  the database, never from the token claim.
- **Logout** writes an audit event; the client discards the token. There is no denylist, so a stolen
  token stays valid until it expires (KI-05).
- **Failed-attempt throttling:** 20 failures per client IP per 60 s, configurable via
  `LOGIN_MAX_FAILURES_PER_MIN`. In-process; see KI-19 for the Redis requirement.
- **MFA is not usable in this build.** The login path *enforces* TOTP when `users.mfa_enabled` is
  true and audits `auth.mfa_failed` on a bad code, but the enrolment and activation endpoints were
  removed in the PS-1 cut, `mfa_secret` is never written by any code path, and no test covers it.
  The branch is unreachable in practice — recorded as KI-27 rather than claimed as a control.
- **OIDC/SAML federation:** not implemented (KI-01).

## 5. Authorisation model

Roles, enforced by `require_role` (`VALID_ROLES` in `routers/admin.py`):
`platform_admin`, `org_admin`, `analyst`, `reviewer`, `readonly`, `auditor`.

| Action | Required role(s) | Where |
| --- | --- | --- |
| Read exercises, replays, reviews, reports | any authenticated user | `exercises.py`, `reviews.py` |
| Import an exercise | `platform_admin`, `org_admin`, `analyst` | `exercises.WRITE_ROLES` |
| Create a review, record a finding | `platform_admin`, `org_admin`, `analyst`, `reviewer` | `reviews.WRITE_ROLES` |
| Approve or reject a finding; change review status | `platform_admin`, `org_admin`, `reviewer` | `reviews.REVIEW_ROLES` |
| Read the audit log, verify the chain | `platform_admin`, `org_admin`, `auditor` | `audit.py` |
| List users, change role or clearance | `platform_admin`, `org_admin` | `admin.py` |

`readonly` holds no write role and is refused on every mutating route. A reviewer is deliberately
*not* permitted to import exercises or create reviews — the person who judges the evidence should
not be the person who chose it.

### 5a. Classification and clearance

Roles express *what kind of action* a user may take; clearance expresses *which records* they may
see. `app/policy.py` implements exactly that and nothing more:

| Element | Behaviour |
| --- | --- |
| `CLASSIFICATION_RANK` | `INTERNAL (1) < RESTRICTED (2) < PROTECTED (3)` |
| Effective clearance | `rank(user.clearance)`, defaulting to `INTERNAL` |
| Read scoping | `scope_query()` applies the tenant filter **and** the clearance filter to every scoped query |
| Platform admins | Bypass the tenant rule only. They do **not** bypass classification. |

Field-level redaction, purpose-gated access and per-record `assert_can_read` were deleted in the PS-1
cut. Nothing in an exercise recording is a marked personal field, and a redaction layer with no
callers is a claim rather than a control. Clearance administration remains available at
`PATCH /admin/users/{id}/clearance` and is audited as `admin.clearance_change`.

## 6. Data protection

- **Transport:** TLS is expected to terminate at the ingress in deployment. The bundled compose file
  speaks plain HTTP inside the network.
- **At rest:** delegated to volume encryption. Application-level envelope encryption is **not**
  implemented.
- **Secrets:** environment variables only. No secret is committed; `.gitignore` excludes `.env`.
  `config.py` ships a development `SECRET_KEY` default — it **must** be overridden before any
  deployment that is reachable by anyone else.
- **Classification:** every exercise and review carries a classification label, and the interface
  labels synthetic data everywhere.
- **Deletion and retention:** no automated purge job. Deleting an exercise is not exposed as an API
  operation in this build.

## 7. Auditability

Events recorded by this build:

`auth.register`, `auth.login`, `auth.logout`, `auth.mfa_failed`, `exercise.import`,
`exercise.import_failed`, `exercise.replay`, `review.create`, `review.status`, `finding.create`,
`finding.review`, `review.report`, `review.report.export`, `audit.verify`, `admin.role_change`,
`admin.clearance_change`.

Each row stores org, user, action, resource, detail (truncated to 2,000 characters), IP, purpose,
UTC timestamp and a monotonic `seq`.

**Integrity.** `row_hash` is SHA-256 over
`seq | prev_hash | organization_id | user_id | action | resource | detail | purpose | ip_address | created_at`,
with the timestamp canonicalised to naive UTC at microsecond precision — a database round trip drops
the timezone marker, and an earlier version failed its own verifier for exactly that reason.

`GET /audit/verify` walks the chain in `seq` order, recomputes each hash, and returns
`{valid, checked, head, tail, broken_at, reason}`. It identifies the first broken link rather than
reporting a generic failure. The chain is append-only by construction: `audit()` takes the current
maximum `seq`, chains to that row's hash, and commits — no route updates or deletes an audit row.

**Purpose is stored but never populated.** The column and hash input exist; no caller passes a
purpose, because purpose-gated access was removed. Do not describe the audit trail as
purpose-attributed.

## 8. Security testing performed

- **49 backend tests**, of which `tests/test_security.py` holds 12: token enforcement across every
  product endpoint, invalid-token rejection, cross-tenant exercise read, tenant-scoped audit list,
  cross-tenant citation refusal, uncited-conclusion refusal, unknown-citation-kind refusal,
  approval gated on a resolvable citation, approved finding carrying its rows, bare-string citation
  coercion, audit-chain verification, and the seeded review's citation resolving.
- **39 browser checks** (`frontend/e2e/smoke.mjs`) including the evidence gate refusing approval of
  an uncited statement, the report's own traceability count, and the audit chain verifying in the
  running app.
- **Tamper drill:** the chain verifies clean; a mutated row then makes verification fail with the
  offending record identified (`test_audit_chain_verifies`).
- **Route matrix:** every GET endpoint in the OpenAPI schema is exercised and asserted not to return
  5xx (`tests/test_route_matrix.py`).

**Not performed:** external penetration test, SAST run, DAST fuzzing, backup/restore drill on real
infrastructure, load or chaos testing, and any execution against PostgreSQL (KI-26). These are
prerequisites for any production claim.
