"""Number existing work orders and distinguish M1, notification and audit jobs."""
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    schema = "m3" if connection.dialect.name == "postgresql" else None
    op.add_column("work_orders", sa.Column("code", sa.String(16)), schema=schema)
    op.add_column("outbox", sa.Column("kind", sa.String(16), nullable=False, server_default="M1"), schema=schema)

    orders = sa.table("work_orders", sa.column("id", sa.String()), sa.column("data", sa.JSON()),
                      sa.column("code", sa.String()), schema=schema)
    existing = connection.execute(sa.select(orders.c.id, orders.c.data)).all()
    def creation(row):
        return datetime.fromisoformat(row.data["createdAt"].replace("Z", "+00:00"))

    counts = Counter()
    for row in sorted(existing, key=lambda row: (creation(row), row.id)):
        day = creation(row).astimezone(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d")
        counts[day] += 1
        if counts[day] > 9999:
            raise ValueError(f"Cannot assign four-digit work order numbers for {day}")
        code = f"WO-{day}-{counts[day]:04d}"
        connection.execute(orders.update().where(orders.c.id == row.id).values(
            code=code, data={**row.data, "code": code}))

    with op.batch_alter_table("work_orders", schema=schema) as batch:
        batch.alter_column("code", existing_type=sa.String(16), nullable=False)
        batch.create_unique_constraint("uq_m3_work_orders_code", ["code"])


def downgrade():
    raise RuntimeError("Restore a verified pre-migration backup to downgrade")
