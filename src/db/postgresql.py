from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool
from sqlalchemy.exc import SQLAlchemyError
from src.db.settings import connection_args, database_url
from src.models.user import User, AuthSession

DATABASE_URL = database_url()
# Neon handles pooling at its pooled endpoint. Bound local connections for direct URLs.
pooled = (DATABASE_URL.host or "").split(".")[0].endswith("-pooler")
options = dict(poolclass=NullPool) if pooled else dict(pool_pre_ping=True, pool_size=5, max_overflow=5, pool_timeout=5)
engine = create_engine(DATABASE_URL, hide_parameters=True, connect_args=connection_args(DATABASE_URL), **options)
SessionLocal = sessionmaker(bind=engine, autoflush=False)
SCHEMA_HEAD = "c68f021d7a02"


def check_ready():
    with engine.connect() as conn:
        if conn.scalars(text("SELECT version_num FROM alembic_version")).all() != [SCHEMA_HEAD]:
            raise SQLAlchemyError("Database revision requires review")
        for table in (User, AuthSession):
            conn.execute(select(table).limit(0))
