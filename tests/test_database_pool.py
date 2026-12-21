"""More requests at once than the pool has connections: they wait their turn, none fails."""
import asyncio

import httpx
from fastapi import Depends, FastAPI
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import QueuePool

from server import database, platform_settings


def test_sixty_requests_at_once_on_a_small_pool_all_succeed(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'pool.db'}", connect_args={"check_same_thread": False},
        poolclass=QueuePool, pool_size=3, max_overflow=0, pool_timeout=2,
    )
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setattr(database, "_request_turns", asyncio.Semaphore(2), raising=False)
    app = FastAPI()

    def signed_in(db: Session = Depends(database.get_db)) -> None:
        db.execute(text("SELECT 1"))  # as require_active_user: the connection is held from here on

    @app.get("/", dependencies=[Depends(signed_in)])
    def endpoint(db: Session = Depends(database.get_db)):
        return db.scalar(text("SELECT 1"))

    async def all_at_once() -> list[int]:
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return [r.status_code for r in await asyncio.gather(*(client.get("/") for _ in range(60)))]

    assert asyncio.run(all_at_once()) == [200] * 60
    assert engine.pool.checkedout() == 0


def test_the_pool_is_larger_than_the_requests_and_fits_in_postgresql():
    pool = database.POOL_SIZE + database.MAX_OVERFLOW
    grading_processes = platform_settings.SETTINGS["grading_concurrency"][1]
    assert database.REQUESTS_AT_ONCE < pool
    assert pool + grading_processes < 97  # max_connections 100, 3 of them kept for the superuser
