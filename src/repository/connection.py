"""Gerenciamento de pool de conexões PostgreSQL com psycopg v3."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from src.config import get_settings

DictConnection = psycopg.Connection[dict[str, Any]]
_pool: ConnectionPool[DictConnection] | None = None


def init_pool(conninfo: str | None = None) -> ConnectionPool[DictConnection]:
    global _pool
    if _pool is None:
        dsn = conninfo or get_settings().database_url
        _pool = ConnectionPool(
            connection_class=psycopg.Connection[dict[str, Any]],
            conninfo=dsn,
            min_size=1,
            max_size=10,
            kwargs={"row_factory": dict_row},
            open=True,
        )
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def get_connection() -> Iterator[DictConnection]:
    pool = init_pool()
    with pool.connection() as conn:
        yield conn


def check_database_health() -> tuple[bool, str | None]:
    try:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 AS ok")
            row = cur.fetchone()
            return (row is not None and row["ok"] == 1), None
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)
