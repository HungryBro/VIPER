import asyncio

from fastapi import Depends
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base
from sqlalchemy.orm import sessionmaker, Session

from .config import settings

# A request keeps its connection between its dependencies and its endpoint, which are separate
# turns on Starlette's 40 threads. When every connection is held that way and every thread waits
# for one, nothing can finish: 30 s later they all fail. So fewer requests than connections use
# the database at once, and the others wait on the event loop, where they hold no thread.
REQUESTS_AT_ONCE = 40
# The rest are for the background workers and for a request that opens a second session.
# PostgreSQL allows 100 in all (its default), and each grading process opens its own.
POOL_SIZE, MAX_OVERFLOW = 20, 40
_request_turns = asyncio.Semaphore(REQUESTS_AT_ONCE)

_pool = {} if settings.database_url.startswith("sqlite") else {"pool_size": POOL_SIZE, "max_overflow": MAX_OVERFLOW}
engine = create_engine(settings.database_url, pool_pre_ping=True, **_pool)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

async def _request_turn():
    async with _request_turns:
        yield


def get_db(_turn: None = Depends(_request_turn)):  # called directly (a worker), it takes no turn
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()
