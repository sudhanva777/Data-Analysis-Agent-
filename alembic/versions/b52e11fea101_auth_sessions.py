"""Track revocable JWT sessions without storing raw tokens."""
from alembic import op
import sqlalchemy as sa

revision = "b52e11fea101"
down_revision = "a04400856bd9"


def upgrade():
    if not op.get_context().as_sql:
        inspector = sa.inspect(op.get_bind())
        if inspector.has_table("auth_sessions"):
            table = "auth_sessions"
            cols = {c["name"]: c for c in inspector.get_columns(table)}
            indexes = inspector.get_indexes(table)
            valid = (
                set(cols) == {"id", "user_id", "expires_at"}
                and all(not c["nullable"] for c in cols.values())
                and all(isinstance(cols[k]["type"], sa.Uuid) for k in ("id", "user_id"))
                and isinstance(cols["expires_at"]["type"], sa.DateTime)
                and cols["expires_at"]["type"].timezone
                and inspector.get_pk_constraint(table)["constrained_columns"] == ["id"]
                and any(f["constrained_columns"] == ["user_id"] and f["referred_table"] == "users"
                        and f["referred_schema"] in (None, inspector.default_schema_name)
                        and f["referred_columns"] == ["id"]
                        and f["options"].get("ondelete") == "CASCADE"
                        for f in inspector.get_foreign_keys(table))
                and all(any(i["column_names"] == [col] and not i["unique"]
                            and not i.get("dialect_options", {}).get("postgresql_where")
                            for i in indexes) for col in ("user_id", "expires_at"))
            )
            if not valid:
                raise RuntimeError("Existing auth_sessions schema differs. Review before migration.")
            return
    op.create_table("auth_sessions",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False))
    for col in ("user_id", "expires_at"):
        op.create_index("ix_auth_sessions_" + col, "auth_sessions", [col])


def downgrade():
    raise RuntimeError("Refusing destructive downgrade of auth_sessions")
