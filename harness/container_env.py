"""Dual-mode isolated database & cache environment (temp SQLite locally, Testcontainers in Docker/CI)."""

from __future__ import annotations

import os
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator

from sut.app.database import configure_engine, get_database_url, reset_and_seed_db


@dataclass(frozen=True)
class DBEnvironmentInfo:
    mode: str
    database_url: str
    redis_url: str | None = None


@contextmanager
def isolated_db_environment() -> Iterator[DBEnvironmentInfo]:
    """Provides a clean, isolated database (and Redis in Docker mode) per run."""
    mode = os.getenv("EVALBENCH_DB_MODE", "sqlite").strip().lower()

    if mode == "testcontainers":
        try:
            from testcontainers.postgres import PostgresContainer  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "EVALBENCH_DB_MODE=testcontainers requires `pip install -e .[docker]`"
            ) from exc

        prev_url = get_database_url()
        enable_redis = os.getenv("EVALBENCH_ENABLE_REDIS", "").strip().lower() == "true"
        with PostgresContainer("postgres:16-alpine") as pg:
            url = pg.get_connection_url().replace("psycopg2", "psycopg")
            redis_url: str | None = None
            if enable_redis:
                from testcontainers.redis import RedisContainer  # type: ignore

                with RedisContainer("redis:7-alpine") as rd:
                    redis_host = rd.get_container_host_ip()
                    redis_port = rd.get_exposed_port(6379)
                    redis_url = f"redis://{redis_host}:{redis_port}/0"
                    configure_engine(url)
                    reset_and_seed_db()
                    try:
                        yield DBEnvironmentInfo(mode="testcontainers", database_url=url, redis_url=redis_url)
                    finally:
                        configure_engine(prev_url)
                return
            configure_engine(url)
            reset_and_seed_db()
            try:
                yield DBEnvironmentInfo(mode="testcontainers", database_url=url, redis_url=None)
            finally:
                configure_engine(prev_url)
        return

    prev_url = get_database_url()
    with tempfile.TemporaryDirectory(prefix="t_apit_db_") as tmpdir:
        db_file = os.path.join(tmpdir, "sut.db")
        url = f"sqlite:///{db_file}"
        configure_engine(url)
        reset_and_seed_db()
        try:
            yield DBEnvironmentInfo(mode="sqlite_isolated", database_url=url, redis_url=None)
        finally:
            configure_engine(prev_url)
