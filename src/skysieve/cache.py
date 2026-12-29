from contextlib import closing
import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Optional


class SQLiteCache:
    def __init__(self, db_path: Optional[Path] = None, ttl_seconds: int = 1800):
        self.db_path = db_path or Path.home() / ".cache" / "skysieve" / "cache.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.ttl = ttl_seconds
        self._init_db()

    def _init_db(self) -> None:
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS query_cache (
                    cache_key TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    created_at REAL NOT NULL
                )
                """
            )

    def get(self, key: str) -> Optional[Any]:
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            row = conn.execute(
                "SELECT payload, created_at FROM query_cache WHERE cache_key = ?",
                (key,),
            ).fetchone()
            if not row:
                return None
            payload, created_at = row
            if time.time() - created_at > self.ttl:
                conn.execute("DELETE FROM query_cache WHERE cache_key = ?", (key,))
                return None
            return json.loads(payload)

    def set(self, key: str, value: Any) -> None:
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute(
                "INSERT OR REPLACE INTO query_cache (cache_key, payload, created_at) VALUES (?, ?, ?)",
                (key, json.dumps(value, default=str), time.time()),
            )

