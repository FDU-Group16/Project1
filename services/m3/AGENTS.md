# M3 implementation rules

Read root `AGENTS.md`, `docs/develop-integration.md`, `docs/dependencies.md`, and `../../contracts/m3-work-orders.md` before edits. `docs/implementation.md` is the original workspace's historical evidence, not this copy's validation. This directory owns M3 only; do not repair missing M1 or D providers by editing their internals or databases.

- Actor identity comes from the directory provider, never request roles/user IDs. Production requires the real HTTP adapter, explicit identity/D-02/M1 configuration and a separate PostgreSQL database; missing configuration fails closed and remote failures never select demo data. Do not process development or unclassified legacy outbox data in production.
- Keep the complete trusted permission set for multi-permission users; the public role is a presentation summary. D-02 rooms use the current user's bearer and provider-side resource scope, never M1's internal service credential. User bearer tokens remain in memory only. Check repair eligibility with the repair permissions supplied by D-01.
- State, history, creation keys, and outbox writes commit atomically. Network I/O happens after a durable lease claim, outside database transactions. Retry identical source, revision, correlation ID and payload.
- A validated M1 receipt is required before IN_PROGRESS/CLOSED. Completing or rejecting acceptance never releases a block. Do not weaken receipt checks to make a demonstration pass.
- Keep all historical actual repair participants for acceptance checks; reassignment must immediately remove the former assignee's access and cannot extend an SLA.
- Preserve ordered Alembic revisions. Never edit an applied revision or use `create_all`/manual SQL changes as a substitute for migrations. PostgreSQL tables and version tracking are scoped to `m3`.
- Keep synthetic actors, room directories, M1 receipts and synthetic order seeds under `tests/`. Maintain the real HTTP consumer contracts in `DEPENDENCIES.json`.
- Run `.venv/bin/python -m pytest services/m3/tests -q`, then `bash scripts/check.sh`. Report SQLite, real PostgreSQL, consumer HTTP fixtures and actual M1/D verification separately. Keep STATUS evidence factual.
