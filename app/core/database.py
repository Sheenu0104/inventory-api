from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

from app.core.config import settings

# check_same_thread is only needed for SQLite (used in local dev); it's a
# no-op for PostgreSQL, which is what a production deployment would use -
# this keeps the same engine setup code working against either database
# without a branch.
connect_args = (
    {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
)

engine = create_engine(settings.database_url, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    """
    FastAPI dependency that yields one DB session per request and always
    closes it afterward, even if the request handler raises - this is what
    prevents connection leaks under load.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
