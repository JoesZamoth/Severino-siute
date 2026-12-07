"""Memória persistente do Severino no PC (SQLite fora do projeto)."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Dict, Iterator, List, Optional

from . import config


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    connection = sqlite3.connect(str(config.DB_PATH), timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


@contextmanager
def _db() -> Iterator[sqlite3.Connection]:
    connection = _connect()
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def init() -> None:
    with _db() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS facts (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                done INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                due_at TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS pending_actions (
                id TEXT PRIMARY KEY,
                tool TEXT NOT NULL,
                arguments TEXT NOT NULL,
                preview TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )


def remember(key: str, value: str) -> Dict[str, Any]:
    with _db() as connection:
        connection.execute(
            "INSERT INTO facts(key, value, updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key.strip()[:200], value.strip()[:2000], _now()),
        )
    return {"ok": True, "mensagem": f"Anotado: {key}."}


def recall() -> List[Dict[str, Any]]:
    with _db() as connection:
        rows = connection.execute("SELECT * FROM facts ORDER BY updated_at DESC LIMIT 50").fetchall()
    return [dict(row) for row in rows]


def forget(key: str) -> Dict[str, Any]:
    with _db() as connection:
        cursor = connection.execute("DELETE FROM facts WHERE key = ?", (key.strip(),))
    return {"ok": True, "removidos": cursor.rowcount}


def add_note(text: str) -> Dict[str, Any]:
    with _db() as connection:
        cursor = connection.execute(
            "INSERT INTO notes(text, created_at) VALUES(?,?)", (text.strip()[:4000], _now())
        )
    return {"ok": True, "id": cursor.lastrowid, "mensagem": "Nota guardada, chefia."}


def list_notes() -> List[Dict[str, Any]]:
    with _db() as connection:
        rows = connection.execute("SELECT * FROM notes ORDER BY id DESC LIMIT 30").fetchall()
    return [dict(row) for row in rows]


def add_task(text: str) -> Dict[str, Any]:
    with _db() as connection:
        cursor = connection.execute(
            "INSERT INTO tasks(text, created_at) VALUES(?,?)", (text.strip()[:1000], _now())
        )
    return {"ok": True, "id": cursor.lastrowid, "mensagem": "Tarefa anotada."}


def list_tasks() -> List[Dict[str, Any]]:
    with _db() as connection:
        rows = connection.execute(
            "SELECT * FROM tasks WHERE done = 0 ORDER BY id LIMIT 50"
        ).fetchall()
    return [dict(row) for row in rows]


def complete_task(task_id: int) -> Dict[str, Any]:
    with _db() as connection:
        cursor = connection.execute("UPDATE tasks SET done = 1 WHERE id = ?", (task_id,))
    return {"ok": cursor.rowcount > 0, "concluidos": cursor.rowcount}


def add_reminder(text: str, due_at: str = "") -> Dict[str, Any]:
    with _db() as connection:
        cursor = connection.execute(
            "INSERT INTO reminders(text, due_at, created_at) VALUES(?,?,?)",
            (text.strip()[:1000], due_at[:80] or None, _now()),
        )
    return {"ok": True, "id": cursor.lastrowid, "mensagem": "Lembrete registrado."}


def list_reminders() -> List[Dict[str, Any]]:
    with _db() as connection:
        rows = connection.execute(
            "SELECT * FROM reminders ORDER BY due_at, id LIMIT 50"
        ).fetchall()
    return [dict(row) for row in rows]


def create_pending(tool: str, arguments: Dict[str, Any], preview: str, pending_id: str) -> str:
    with _db() as connection:
        connection.execute(
            "INSERT INTO pending_actions(id, tool, arguments, preview, created_at) VALUES(?,?,?,?,?)",
            (pending_id, tool, json_dumps(arguments), preview[:2000], _now()),
        )
    return pending_id


def get_pending(pending_id: str) -> Optional[Dict[str, Any]]:
    with _db() as connection:
        row = connection.execute(
            "SELECT * FROM pending_actions WHERE id = ?", (pending_id,)
        ).fetchone()
    if row is None:
        return None
    data = dict(row)
    data["arguments"] = json_loads(data["arguments"])
    return data


def list_pending() -> List[Dict[str, Any]]:
    with _db() as connection:
        rows = connection.execute(
            "SELECT id, tool, preview, created_at FROM pending_actions ORDER BY created_at DESC LIMIT 20"
        ).fetchall()
    return [dict(row) for row in rows]


def drop_pending(pending_id: str) -> None:
    with _db() as connection:
        connection.execute("DELETE FROM pending_actions WHERE id = ?", (pending_id,))


def json_dumps(value: Any) -> str:
    import json

    return json.dumps(value, ensure_ascii=False)


def json_loads(value: str) -> Any:
    import json

    try:
        return json.loads(value)
    except ValueError:
        return {}
