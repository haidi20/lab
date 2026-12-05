from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Iterable


class SQLiteOrderStore:
    def __init__(self, path: str | Path) -> None:
        self.connection = sqlite3.connect(str(path), check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA busy_timeout = 5000")
        self.connection.execute("PRAGMA journal_mode = WAL")
        self.connection.execute("PRAGMA synchronous = NORMAL")
        self._bot_state_lock = threading.RLock()
        self._db_lock = threading.RLock()
        self._initialize()

    def close(self) -> None:
        with self._db_lock:
            self.connection.close()

    def _initialize(self) -> None:
        with self._db_lock, self.connection:
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS orders (
                    invoice TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS ledger_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    invoice TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    amount INTEGER NOT NULL,
                    UNIQUE(invoice, event_type)
                )
                """
            )
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS bot_states (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS deposit_tickets (
                    ticket_no TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS webhook_events (
                    event_key TEXT PRIMARY KEY,
                    invoice TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    received_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    invoice TEXT NOT NULL,
                    action TEXT NOT NULL,
                    status TEXT NOT NULL,
                    message TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(invoice, action, status, message)
                )
                """
            )
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS processed_updates (
                    update_id INTEGER PRIMARY KEY,
                    processed_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS update_errors (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    update_id INTEGER NOT NULL,
                    error TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(update_id, error, payload)
                )
                """
            )

    @staticmethod
    def _db_locked(method):
        def locked(self, *args, **kwargs):
            with self._db_lock:
                return method(self, *args, **kwargs)
        return locked

    def save_unlocked(self, order: dict[str, object]) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO orders(invoice, payload, status) VALUES (?, ?, ?)
                ON CONFLICT(invoice) DO UPDATE SET payload = excluded.payload,
                    status = excluded.status, updated_at = CURRENT_TIMESTAMP
                """,
                (
                    str(order["invoice"]),
                    json.dumps(order, sort_keys=True),
                    str(order.get("status", "Pending")),
                ),
            )

    @_db_locked
    def find_unlocked(self, invoice: str) -> dict[str, object]:
        row = self.connection.execute(
            "SELECT payload FROM orders WHERE invoice = ?", (invoice,)
        ).fetchone()
        if row is None:
            raise KeyError(f"Invoice tidak ditemukan: {invoice}")
        return dict(json.loads(row["payload"]))

    @_db_locked
    def find_all_unlocked(self) -> list[dict[str, object]]:
        rows = self.connection.execute("SELECT payload FROM orders ORDER BY invoice").fetchall()
        return [dict(json.loads(row["payload"])) for row in rows]

    def ledger_entries(self, invoice: str) -> list[dict[str, object]]:
        with self._db_lock:
            rows = self.connection.execute(
                "SELECT invoice, event_type, amount FROM ledger_entries WHERE invoice = ? ORDER BY id",
                (invoice,),
            ).fetchall()
        return [dict(row) for row in rows]

    @_db_locked
    def record_ledger_unlocked(self, invoice: str, event_type: str, amount: int) -> bool:
        try:
            with self.connection:
                self.connection.execute(
                    "INSERT INTO ledger_entries(invoice, event_type, amount) VALUES (?, ?, ?)",
                    (invoice, event_type, amount),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    @_db_locked
    def save_deposit_unlocked(self, deposit: dict[str, object]) -> None:
        ticket_no = str(deposit.get("notes", ""))
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO deposit_tickets(ticket_no, payload, status) VALUES (?, ?, ?)
                ON CONFLICT(ticket_no) DO UPDATE SET payload = excluded.payload,
                    status = excluded.status, updated_at = CURRENT_TIMESTAMP
                """,
                (ticket_no, json.dumps(deposit, sort_keys=True), str(deposit.get("status", "Pending"))),
            )

    @_db_locked
    def find_deposit_unlocked(self, ticket_no: str) -> dict[str, object]:
        row = self.connection.execute(
            "SELECT payload FROM deposit_tickets WHERE ticket_no = ?", (ticket_no,)
        ).fetchone()
        if row is None:
            raise KeyError(f"Tiket deposit tidak ditemukan: {ticket_no}")
        return json.loads(row["payload"])

    @_db_locked
    def find_pending_deposits_unlocked(self) -> list[dict[str, object]]:
        rows = self.connection.execute(
            "SELECT payload FROM deposit_tickets WHERE status = 'Pending' ORDER BY rowid"
        ).fetchall()
        return [dict(json.loads(row["payload"])) for row in rows]

    @_db_locked
    def record_webhook_unlocked(self, payload: dict[str, object]) -> bool:
        invoice = str(payload.get("ref_id", ""))
        status = str(payload.get("status", ""))
        message = str(payload.get("message", ""))
        event_key = f"{invoice}:{status}:{message}"
        try:
            with self.connection:
                self.connection.execute(
                    "INSERT INTO webhook_events(event_key, invoice, payload, status) VALUES (?, ?, ?, ?)",
                    (event_key, invoice, json.dumps(payload, sort_keys=True), status),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    def webhook_events(self) -> list[dict[str, object]]:
        with self._db_lock:
            rows = self.connection.execute(
                "SELECT event_key, invoice, payload, status FROM webhook_events ORDER BY received_at, event_key"
            ).fetchall()
        return [
            {
                "event_key": row["event_key"],
                "invoice": row["invoice"],
                "payload": json.loads(row["payload"]),
                "status": row["status"],
            }
            for row in rows
        ]

    @_db_locked
    def record_audit_unlocked(self, invoice: str, action: str, status: str, message: str) -> bool:
        try:
            with self.connection:
                self.connection.execute(
                    "INSERT INTO audit_logs(invoice, action, status, message) VALUES (?, ?, ?, ?)",
                    (invoice, action, status, message),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    def audit_logs(self) -> list[dict[str, object]]:
        with self._db_lock:
            rows = self.connection.execute(
                "SELECT invoice, action, status, message FROM audit_logs ORDER BY id"
            ).fetchall()
        return [dict(row) for row in rows]

    @_db_locked
    def record_update_error_unlocked(self, update_id: int, error: str, payload: object) -> bool:
        serialized_payload = json.dumps(payload, sort_keys=True, default=str)
        try:
            with self.connection:
                self.connection.execute(
                    "INSERT INTO update_errors(update_id, error, payload) VALUES (?, ?, ?)",
                    (update_id, error, serialized_payload),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    def update_errors(self) -> list[dict[str, object]]:
        with self._db_lock:
            rows = self.connection.execute(
                "SELECT update_id, error, payload FROM update_errors ORDER BY id"
            ).fetchall()
        return [dict(row) for row in rows]

    @_db_locked
    def claim_update_unlocked(self, update_id: int) -> bool:
        try:
            with self.connection:
                self.connection.execute(
                    "INSERT INTO processed_updates(update_id) VALUES (?)", (int(update_id),)
                )
            return True
        except sqlite3.IntegrityError:
            return False

    @_db_locked
    def release_update_unlocked(self, update_id: int) -> None:
        with self.connection:
            self.connection.execute(
                "DELETE FROM processed_updates WHERE update_id = ?", (int(update_id),)
            )

    @_db_locked
    def prune_processed_updates_unlocked(self, keep: int = 5000) -> int:
        keep = max(int(keep), 0)
        with self.connection:
            self.connection.execute(
                """
                DELETE FROM processed_updates
                WHERE update_id NOT IN (
                    SELECT update_id FROM processed_updates ORDER BY update_id DESC LIMIT ?
                )
                """,
                (keep,),
            )
        return self.connection.total_changes

    @_db_locked
    def save_bot_state_unlocked(self, key: str, value: object, ttl_seconds: int) -> None:
        expires_at = int(time.time()) + max(int(ttl_seconds), 0)
        payload = json.dumps(value, sort_keys=True, default=str)
        with self._bot_state_lock, self.connection:
            self.connection.execute(
                """
                INSERT INTO bot_states(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (f"botstate:{key}", f"{expires_at}\n{payload}"),
            )

    @_db_locked
    def load_bot_state_unlocked(self, key: str) -> object | None:
        with self._bot_state_lock:
            row = self.connection.execute(
                "SELECT value FROM bot_states WHERE key = ?", (f"botstate:{key}",)
            ).fetchone()
        if row is None:
            return None
        expires_at, _, payload = str(row["value"]).partition("\n")
        try:
            if int(expires_at) <= int(time.time()):
                self.delete_bot_state_unlocked(key)
                return None
            return json.loads(payload)
        except (TypeError, ValueError):
            self.delete_bot_state_unlocked(key)
            return None

    @_db_locked
    def delete_bot_state_unlocked(self, key: str) -> None:
        with self._bot_state_lock, self.connection:
            self.connection.execute("DELETE FROM bot_states WHERE key = ?", (f"botstate:{key}",))

    @_db_locked
    def prune_expired_bot_state_unlocked(self) -> int:
        now = str(int(time.time()))
        with self._bot_state_lock, self.connection:
            cursor = self.connection.execute(
                """
                DELETE FROM bot_states
                WHERE key LIKE 'botstate:%'
                  AND CAST(substr(value, 1, instr(value, char(10)) - 1) AS INTEGER) <= ?
                """,
                (now,),
            )
            return cursor.rowcount

    @_db_locked
    def get_update_offset_unlocked(self) -> int:
        row = self.connection.execute(
            "SELECT value FROM bot_states WHERE key = 'update_offset'"
        ).fetchone()
        return int(row["value"]) if row else 0

    @_db_locked
    def set_update_offset_unlocked(self, value: int) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO bot_states(key, value) VALUES ('update_offset', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (str(int(value)),),
            )

    def save(self, order: dict[str, object]) -> None:
        self.save_unlocked(order)

    def find(self, invoice: str) -> dict[str, object]:
        return self.find_unlocked(invoice)

    def find_all(self) -> list[dict[str, object]]:
        return self.find_all_unlocked()

    def record_ledger(self, invoice: str, event_type: str, amount: int) -> bool:
        return self.record_ledger_unlocked(invoice, event_type, amount)

    def save_deposit(self, deposit: dict[str, object]) -> None:
        self.save_deposit_unlocked(deposit)

    def find_deposit(self, ticket_no: str) -> dict[str, object]:
        return self.find_deposit_unlocked(ticket_no)

    def find_pending_deposits(self) -> list[dict[str, object]]:
        return self.find_pending_deposits_unlocked()

    def record_webhook(self, payload: dict[str, object]) -> bool:
        return self.record_webhook_unlocked(payload)

    def record_audit(self, invoice: str, action: str, status: str, message: str) -> bool:
        return self.record_audit_unlocked(invoice, action, status, message)

    def record_update_error(self, update_id: int, error: str, payload: object) -> bool:
        return self.record_update_error_unlocked(update_id, error, payload)

    def claim_update(self, update_id: int) -> bool:
        return self.claim_update_unlocked(update_id)

    def release_update(self, update_id: int) -> None:
        self.release_update_unlocked(update_id)

    def prune_processed_updates(self, keep: int = 5000) -> int:
        return self.prune_processed_updates_unlocked(keep)

    def save_bot_state(self, key: str, value: object, ttl_seconds: int) -> None:
        self.save_bot_state_unlocked(key, value, ttl_seconds)

    def load_bot_state(self, key: str) -> object | None:
        return self.load_bot_state_unlocked(key)

    def delete_bot_state(self, key: str) -> None:
        self.delete_bot_state_unlocked(key)

    def prune_expired_bot_state(self) -> int:
        return self.prune_expired_bot_state_unlocked()

    def get_update_offset(self) -> int:
        return self.get_update_offset_unlocked()

    def set_update_offset(self, value: int) -> None:
        self.set_update_offset_unlocked(value)
