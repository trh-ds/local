import logging
import sqlite3
from importlib.resources import files

log = logging.getLogger(__name__)


def migrate(conn: sqlite3.Connection) -> int:
    """Apply store/migrations/NNNN_name.sql in order; PRAGMA user_version is the schema version.

    Each migration runs in one transaction with its version bump, so a failure leaves
    the database at the previous version. Never edit an applied migration; add a new one.
    """
    current: int = conn.execute("PRAGMA user_version").fetchone()[0]
    scripts = sorted(
        (int(f.name.split("_", 1)[0]), f)
        for f in files("orvix_engine.store").joinpath("migrations").iterdir()
        if f.name.endswith(".sql")
    )
    for version, script in scripts:
        if version <= current:
            continue
        try:
            conn.executescript(
                f"BEGIN;\n{script.read_text()}\nPRAGMA user_version = {version};\nCOMMIT;"
            )
        except sqlite3.Error:
            conn.rollback()
            raise
        log.info("applied migration %s", script.name)
        current = version
    return current
