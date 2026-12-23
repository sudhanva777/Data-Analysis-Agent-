"""Enforce case-insensitive email uniqueness without rewriting user data."""
from alembic import op
import sqlalchemy as sa

revision = "c68f021d7a02"
down_revision = "b52e11fea101"


def upgrade():
    if not op.get_context().as_sql:
        connection = op.get_bind()
        # Avoid reporting the conflicting email through a failed CREATE INDEX.
        connection.execute(sa.text("LOCK TABLE users IN SHARE MODE"))
        if connection.scalar(sa.text(
            "SELECT EXISTS (SELECT 1 FROM users GROUP BY lower(email) HAVING count(*) > 1)"
        )):
            raise RuntimeError("Mixed-case duplicate accounts require manual review. No accounts changed.")
        for index in sa.inspect(connection).get_indexes("users"):
            if index["name"] == "ix_users_email_lower":
                if (index["unique"] and index.get("expressions") in
                        (["lower((email)::text)"], ["lower(email)"])
                        and not index.get("dialect_options", {}).get("postgresql_where")):
                    return
                raise RuntimeError("Existing email expression index differs. Review before migration.")
    op.create_index("ix_users_email_lower", "users", [sa.text("lower(email)")], unique=True)


def downgrade():
    raise RuntimeError("Refusing to remove account uniqueness protection")
