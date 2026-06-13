"""SQLite persistence for Stripe webhook events.

The events table treats the Stripe event ID as a unique key so that Stripe's
at-least-once delivery (retries) never produces duplicate rows.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS stripe_events (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    stripe_event_id     TEXT    NOT NULL UNIQUE,
    event_type          TEXT    NOT NULL,
    created             INTEGER,
    payload             TEXT    NOT NULL,
    discord_status      TEXT    NOT NULL DEFAULT 'pending',
    discord_error       TEXT,
    received_at         TEXT    NOT NULL,
    processed_at        TEXT
);
"""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _connect(database_path: str) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(database_path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(database_path: str) -> None:
    """Create the events table if it does not already exist."""
    with _connect(database_path) as conn:
        conn.executescript(SCHEMA)


def insert_event(
    database_path: str,
    *,
    stripe_event_id: str,
    event_type: str,
    created: Optional[int],
    payload: str,
) -> bool:
    """Insert a new event row.

    Returns True if a row was inserted, False if the event already existed
    (idempotent handling of Stripe retries).
    """
    with _connect(database_path) as conn:
        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO stripe_events
                (stripe_event_id, event_type, created, payload,
                 discord_status, received_at)
            VALUES (?, ?, ?, ?, 'pending', ?)
            """,
            (stripe_event_id, event_type, created, payload, _utc_now()),
        )
        return cursor.rowcount > 0


def update_discord_status(
    database_path: str,
    *,
    stripe_event_id: str,
    status: str,
    error: Optional[str] = None,
) -> None:
    """Record the outcome of the Discord delivery attempt for an event."""
    with _connect(database_path) as conn:
        conn.execute(
            """
            UPDATE stripe_events
               SET discord_status = ?,
                   discord_error  = ?,
                   processed_at   = ?
             WHERE stripe_event_id = ?
            """,
            (status, error, _utc_now(), stripe_event_id),
        )


def get_event(database_path: str, stripe_event_id: str) -> Optional[sqlite3.Row]:
    """Return a single event row by Stripe event ID, or None."""
    with _connect(database_path) as conn:
        cursor = conn.execute(
            "SELECT * FROM stripe_events WHERE stripe_event_id = ?",
            (stripe_event_id,),
        )
        return cursor.fetchone()
