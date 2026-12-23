"""
safe-agent-once — stop an AI agent from doing the same thing twice.

One file. Standard library only (sqlite3). Python 3.9+. MIT license.

    from safe_agent_once import once, AlreadyDone

    @once(key=lambda to, subject, body: f"email:{to}:{subject}", ttl_sec=3600)
    def send_email(to, subject, body):
        return mailer.send(to, subject, body)

    send_email("client@example.com", "Invoice #42", "...")   # sends
    send_email("client@example.com", "Invoice #42", "...")   # skipped -> AlreadyDone

Why this exists: the most common production accident with tool-calling agents is a
duplicate side effect. A retry, a timeout or a second tool call sends the same email,
posts the same message or books the same expense twice. "Don't do it twice" in the
prompt does not prevent that. A key that can be claimed exactly once, *before* acting,
does.

How it works
- The first caller claims the key with a SQLite UNIQUE insert (no read-then-write race,
  safe across threads and processes on one machine).
- Later callers get AlreadyDone with the first call's recorded result.
- If the function raises, the key is released so a retry can run.
  If it succeeds, the key is never released before ttl_sec.

What this free version does NOT do (see the Safe AI Agent Pack):
human approval before a risky action, an outbox with leases and crash recovery for
"did it run or not?", an API-key audit, and the 18-test suite.
https://growl-ai.com/store/en#card-safe-agent
"""
from __future__ import annotations

import functools
import inspect
import os
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional, Tuple, Union

__all__ = ["OnceStore", "once", "AlreadyDone"]
__version__ = "0.1.1"

DEFAULT_DB_ENV = "SAFE_AGENT_ONCE_DB"
DEFAULT_DB_PATH = "safe_agent_once.db"


class OnceStore:
    """A tiny SQLite table of keys that can each be claimed once."""

    def __init__(self, db_path: Union[str, Path, None] = None):
        path = db_path or os.environ.get(DEFAULT_DB_ENV) or DEFAULT_DB_PATH
        self.db_path = Path(path)
        if self.db_path.parent and not self.db_path.parent.exists():
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = self._connect()
        try:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS once_keys (
                       key        TEXT PRIMARY KEY,
                       claimed_at REAL NOT NULL,
                       expires_at REAL NOT NULL,
                       result     TEXT
                   )"""
            )
            conn.commit()
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def claim(self, key: str, ttl_sec: int = 86400) -> Tuple[bool, Optional[str]]:
        """(True, None) if you got the key; (False, first_result) if someone already did."""
        if not key:
            raise ValueError("key must not be empty")
        now = time.time()
        conn = self._connect()
        try:
            conn.execute("DELETE FROM once_keys WHERE expires_at < ?", (now,))
            try:
                conn.execute(
                    "INSERT INTO once_keys (key, claimed_at, expires_at, result) VALUES (?, ?, ?, NULL)",
                    (key, now, now + max(1, int(ttl_sec))),
                )
                conn.commit()
                return True, None
            except sqlite3.IntegrityError:
                row = conn.execute("SELECT result FROM once_keys WHERE key = ?", (key,)).fetchone()
                conn.commit()
                return False, (row[0] if row else None)
        finally:
            conn.close()

    def record_result(self, key: str, result: Optional[str]) -> None:
        conn = self._connect()
        try:
            conn.execute(
                "UPDATE once_keys SET result = ? WHERE key = ?",
                (result[:2000] if isinstance(result, str) else None, key),
            )
            conn.commit()
        finally:
            conn.close()

    def release(self, key: str) -> None:
        """Give the key back. Only after the action FAILED, never after it succeeded."""
        conn = self._connect()
        try:
            conn.execute("DELETE FROM once_keys WHERE key = ?", (key,))
            conn.commit()
        finally:
            conn.close()


@dataclass(frozen=True)
class AlreadyDone:
    """Returned instead of running the function a second time. Falsy."""

    key: str
    previous_result: Optional[str]

    def __bool__(self) -> bool:
        return False


_default_store: Optional[OnceStore] = None


def _get_default_store() -> OnceStore:
    global _default_store
    if _default_store is None:
        _default_store = OnceStore()
    return _default_store


def once(
    key: Callable[..., str],
    ttl_sec: int = 86400,
    store: Optional[OnceStore] = None,
):
    """Run the decorated function at most once per key within ttl_sec.

    Pick the key from what the side effect is *about* (recipient + subject,
    date + amount + vendor), not from a request id: a retry gets a new request id.
    Works on plain functions and on ``async def`` functions.
    """

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        if inspect.iscoroutinefunction(fn):

            @functools.wraps(fn)
            async def async_wrapper(*args, **kwargs):
                s = store or _get_default_store()
                k = key(*args, **kwargs)
                ok, previous = s.claim(k, ttl_sec=ttl_sec)
                if not ok:
                    return AlreadyDone(k, previous)
                try:
                    result = await fn(*args, **kwargs)
                except BaseException:
                    s.release(k)
                    raise
                s.record_result(k, None if result is None else str(result))
                return result

            return async_wrapper

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            s = store or _get_default_store()
            k = key(*args, **kwargs)
            ok, previous = s.claim(k, ttl_sec=ttl_sec)
            if not ok:
                return AlreadyDone(k, previous)
            try:
                result = fn(*args, **kwargs)
            except BaseException:
                s.release(k)
                raise
            s.record_result(k, None if result is None else str(result))
            return result

        return wrapper

    return decorator
