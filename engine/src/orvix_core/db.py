import os
import sqlite3
import threading
import time
from pathlib import Path

_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def now_ms() -> int:
    return time.time_ns() // 1_000_000


def new_id() -> str:
    """ULID: 48-bit ms timestamp + 80 random bits, Crockford base32 (sortable by time)."""
    n = (now_ms() << 80) | int.from_bytes(os.urandom(10))
    return "".join(_CROCKFORD[(n >> s) & 31] for s in range(125, -1, -5))


def connect(path: Path) -> sqlite3.Connection:
    # check_same_thread=False only so Database.close() can close it at shutdown;
    # each connection is still used by exactly one thread.
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


class Database:
    """One SQLite connection per thread (sqlite3 connections are not thread-safe)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._local = threading.local()
        self._all: list[sqlite3.Connection] = []
        self._lock = threading.Lock()

    @property
    def conn(self) -> sqlite3.Connection:
        conn: sqlite3.Connection | None = getattr(self._local, "conn", None)
        if conn is None:
            conn = connect(self.path)
            self._local.conn = conn
            with self._lock:
                self._all.append(conn)
        return conn

    def close(self) -> None:
        with self._lock:
            for conn in self._all:
                conn.close()
            self._all.clear()
        self._local = threading.local()
