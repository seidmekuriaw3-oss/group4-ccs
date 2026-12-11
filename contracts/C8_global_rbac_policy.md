# C8 — Global RBAC and PII Policy

## Contract identity and versioning

| Field | Value |
|---|---|
| Contract | C8 |
| Version | 1.0.0 |
| Status | Active |
| Enforcement | PostgreSQL roles, schema/table grants, masked views, pgAudit |

This contract follows semantic versioning. A patch clarifies policy; a minor
release may add a role or grant without widening existing access; a major
release is required for a changed role meaning, exposed data, or breaking
permission change. Database migrations are the source of truth. Login accounts,
credentials, secret rotation, and membership assignment are provisioned by
operations and are not stored in SQL migrations or source control.

## Principals and least-privilege matrix

The five named roles are non-login privilege groups. Provision a separate
login principal and grant it only the applicable group; never enable login on
these shared roles.

| Group role | Intended principal | Permitted access |
|---|---|---|
| `dba_admin` | Authorized database administrators | Manage application schemas and objects; read/write all application tables; read the audit table. Not a PostgreSQL superuser. |
| `etl_service` | ETL workload identity | Read C7 extract views; insert/update staging records; read run/quality metadata and quarantine; use the lifecycle procedures to update run state, watermark, and rejected rows; read/write dimensions and facts. No audit-table access or direct customer-view access. |
| `analyst` | Approved analysts | Read analytical views and the masked customer view only. No raw staging, fact, or dimension table access. |
| `exec_dashboard` | Executive dashboard identity | Read daily sales and delivery summary views only. |
| `ops_manager` | Operations identity | Read delivery summary and masked customer view. No audit, raw customer, or staging access. |

All roles require database `CONNECT`. The migration revokes application schema
and table access from `PUBLIC`; no role receives `CREATE` on `public`. Roles
have no passwords, `SUPERUSER`, `CREATEDB`, `CREATEROLE`, or replication
privileges. A login that belongs to multiple groups receives the union of
those grants, so memberships must be reviewed as carefully as direct grants.

## PII and view schemas

Customer identifiers, names, email, phone, and street address in
`warehouse.dim_customer` are restricted to ETL/database administration. Do
not grant direct access to that table to analysts, dashboard identities, or
operations users. Approved analytical access is through
`warehouse.vw_customers_masked`, which exposes the surrogate key, a generated
`Customer-<key>` label, partially masked email/phone, and coarse location; it
omits natural customer IDs, names, and street address.

Database logs must not include bound parameter values (`pgaudit.log_parameter`
is off). Audit text may still contain SQL literals, so applications should
use bound parameters and log access must remain restricted. The masked view is
not a substitute for authorization: direct base-table grants remain denied.

## Audit and operational SLAs

* DDL, role changes, and writes are emitted by pgAudit to the PostgreSQL
  server log; DDL command/object metadata is also recorded in
  `ccs.admin_action_audit`.
* pgAudit is loaded at server start. A database restart is required after a
  change to `shared_preload_libraries`.
* Successful DDL audit rows are written in the same transaction as the DDL;
  a rolled-back DDL operation has no committed audit row. pgAudit server logs
  are the complementary statement-level source.
* Audit-table records are available to `dba_admin` only by default. Operations
  must export/retain server logs and archived WAL according to the
  institution's retention policy; a logging-sink failure is an operational
  alert and cannot be guaranteed to abort PostgreSQL statements. The local
  Compose stack does not claim off-host durability.
* WAL archiving alone is not a complete PITR backup: take and verify base
  backups, retain every required WAL segment, monitor archive storage/failures,
  and exercise recovery with a `restore_command`. The Compose archive volume is
  local and has no automated retention or restore orchestration.
* Access changes take effect for new permission checks. For emergency
  revocation, terminate affected existing sessions and verify access using
  the target login identity.

## Error codes

An application adapter should normalize these errors without returning
database internals or PII to an end user:

| C8 code | Database condition | Action |
|---|---|---|
| `C8-001` | Unauthorized object access (`42501`) | Deny; do not fall back to a broader role or raw table |
| `C8-002` | Invalid login/authentication (`28000`, `28P01`) | Deny and alert operations; never retry credentials indefinitely |
| `C8-003` | Requested role unavailable (`0P000`) | Deny and verify provisioned membership |
| `C8-004` | pgAudit not preloaded (`55000` or extension/load failure) | Fail deployment readiness; do not run without the required audit configuration |
| `C8-005` | Transactional DDL audit insert failure (`58000`) | Fail the DDL transaction and alert; do not return a success-shaped response |
| `C8-006` | Database unavailable (`08xxx`) | Return a retryable service error without exposing connection details |

## Sample access and error payloads

Example masked customer result:

```json
{
  "customer_key": 42,
  "customer_label": "Customer-42",
  "email_masked": "a***@example.test",
  "phone_masked": "***1234",
  "city": "Toronto",
  "region": "ON",
  "country": "CA"
}
```

Example normalized denial (the SQLSTATE is retained only for authorized
diagnostics):

```json
{
  "contract": "C8",
  "version": "1.0.0",
  "error": {
    "code": "C8-001",
    "message": "Access denied",
    "retryable": false,
    "request_id": "0a9f91e1-9e34-4146-9127-1234fb3c1a20"
  }
}
```