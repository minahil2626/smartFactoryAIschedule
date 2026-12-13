"""SQLite database engine and session management using SQLAlchemy."""
import os
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[2]
IS_VERCEL = bool(os.environ.get("VERCEL"))
DEFAULT_DB_PATH = Path("/tmp/smartfactory.db") if IS_VERCEL else (BACKEND_DIR / "smartfactory.db")
DATABASE_URL = os.environ.get("SMARTFACTORY_DATABASE_URL", f"sqlite:///{DEFAULT_DB_PATH.as_posix()}")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
