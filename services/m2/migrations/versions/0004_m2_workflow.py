"""Application workflow and approval storage. Existing core rows stay private."""
from alembic import op

revision = "0004_m2_workflow"
down_revision = "0003_creation_keys"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE m2.applications ADD COLUMN code TEXT""")
    op.execute("""ALTER TABLE m2.applications ADD COLUMN activity_type TEXT""")
    op.execute("""ALTER TABLE m2.applications ADD COLUMN title TEXT""")
    op.execute("""ALTER TABLE m2.applications ADD COLUMN description TEXT""")
    op.execute("""ALTER TABLE m2.applications ADD COLUMN room_name TEXT""")
    op.execute("""ALTER TABLE m2.applications ADD COLUMN status TEXT""")
    op.execute("""ALTER TABLE m2.applications ADD COLUMN version INTEGER""")
    op.execute("""ALTER TABLE m2.applications ADD COLUMN m1_sync_state TEXT""")
    op.execute("""ALTER TABLE m2.applications ADD COLUMN m1_revision INTEGER""")
    op.execute("""ALTER TABLE m2.applications ADD COLUMN submit_attempts INTEGER DEFAULT 0 NOT NULL""")
    op.execute("""ALTER TABLE m2.applications ADD COLUMN updated_at TIMESTAMP WITH TIME ZONE""")
    op.execute("""ALTER TABLE m2.applications ADD COLUMN workflow_snapshot JSONB""")
    op.execute("""ALTER TABLE m2.applications ADD CONSTRAINT ck_applications_status CHECK (status IN ('SUBMITTING','PENDING_DEPT','PENDING_VENUE','APPROVED','REJECTED','WITHDRAWN','EXPIRED','CANCELLED','CONFLICT','SUBMIT_FAILED'))""")
    op.execute("""ALTER TABLE m2.applications ADD CONSTRAINT ck_applications_sync_state CHECK (m1_sync_state IN ('HELD','RELEASING','RELEASED','RELEASE_FAILED'))""")
    op.execute("""ALTER TABLE m2.applications ADD CONSTRAINT ck_applications_workflow_numbers CHECK (m1_revision IN (1,2) AND submit_attempts >= 0 AND version > 0)""")
    op.execute("""ALTER TABLE m2.applications ADD CONSTRAINT uq_applications_code UNIQUE (code)""")
    op.execute("""CREATE INDEX ix_applications_room_slot ON m2.applications (room_id, start_at, end_at, status)""")
    op.execute("""CREATE TABLE m2.code_counters (
	day DATE NOT NULL,
	last_value INTEGER NOT NULL,
	CONSTRAINT pk_code_counters PRIMARY KEY (day),
	CONSTRAINT ck_code_counters_daily_limit CHECK (last_value BETWEEN 1 AND 9999)
)""")
    op.execute("""CREATE TABLE m2.approval_tasks (
	id UUID NOT NULL,
	application_id UUID NOT NULL,
	level TEXT NOT NULL,
	department_id TEXT,
	status TEXT NOT NULL,
	deadline_at TIMESTAMP WITH TIME ZONE NOT NULL,
	version INTEGER NOT NULL,
	handled_by TEXT,
	handled_by_name TEXT,
	handled_at TIMESTAMP WITH TIME ZONE,
	comment TEXT,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_approval_tasks PRIMARY KEY (id),
	CONSTRAINT ck_approval_tasks_level CHECK (level IN ('DEPT','VENUE')),
	CONSTRAINT ck_approval_tasks_status CHECK (status IN ('PENDING','APPROVED','REJECTED','EXPIRED','CLOSED')),
	CONSTRAINT fk_approval_tasks_application_id_applications FOREIGN KEY(application_id) REFERENCES m2.applications (application_id)
)""")
    op.execute("""CREATE INDEX ix_approval_tasks_due ON m2.approval_tasks (status, deadline_at)""")
    op.execute("""CREATE UNIQUE INDEX uq_approval_tasks_level ON m2.approval_tasks (application_id, level)""")
    op.execute("""CREATE UNIQUE INDEX uq_approval_tasks_pending ON m2.approval_tasks (application_id) WHERE status = 'PENDING'""")
    op.execute("""CREATE TABLE m2.application_events (
	id UUID NOT NULL,
	application_id UUID NOT NULL,
	type TEXT NOT NULL,
	actor_id TEXT NOT NULL,
	actor_name TEXT NOT NULL,
	detail JSONB NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_application_events PRIMARY KEY (id),
	CONSTRAINT fk_application_events_application_id_applications FOREIGN KEY(application_id) REFERENCES m2.applications (application_id)
)""")
    op.execute("""CREATE INDEX ix_application_events_application_id ON m2.application_events (application_id)""")
    op.execute("""CREATE TABLE m2.outbox (
	id UUID NOT NULL,
	application_id UUID NOT NULL,
	kind TEXT NOT NULL,
	payload JSONB NOT NULL,
	idempotency_key TEXT NOT NULL,
	status TEXT NOT NULL,
	attempts INTEGER NOT NULL,
	next_attempt_at TIMESTAMP WITH TIME ZONE NOT NULL,
	last_error TEXT,
	lease_token UUID,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_outbox PRIMARY KEY (id),
	CONSTRAINT ck_outbox_kind CHECK (kind IN ('M1_BLOCK','NOTIFICATION','AUDIT')),
	CONSTRAINT ck_outbox_status CHECK (status IN ('PENDING','DONE','FAILED')),
	CONSTRAINT ck_outbox_attempts CHECK (attempts >= 0),
	CONSTRAINT fk_outbox_application_id_applications FOREIGN KEY(application_id) REFERENCES m2.applications (application_id),
	CONSTRAINT uq_outbox_idempotency_key UNIQUE (idempotency_key)
)""")
    op.execute("""CREATE INDEX ix_outbox_due ON m2.outbox (status, next_attempt_at)""")
    op.execute("""CREATE TABLE m2.submission_keys (
	user_id TEXT NOT NULL,
	key TEXT NOT NULL,
	digest TEXT NOT NULL,
	application_id UUID NOT NULL,
	response_status INTEGER,
	response_body JSONB,
	CONSTRAINT pk_submission_keys PRIMARY KEY (user_id, key),
	CONSTRAINT uq_submission_keys_application_id UNIQUE (application_id),
	CONSTRAINT fk_submission_keys_application_id_applications FOREIGN KEY(application_id) REFERENCES m2.applications (application_id)
)""")


def downgrade():
    raise RuntimeError("Downgrading would discard workflow data. Use a reviewed forward migration.")
