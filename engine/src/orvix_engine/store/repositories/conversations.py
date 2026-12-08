"""Conversations and turns. All SQL for these tables lives here, parameterised only."""

import json
import sqlite3
from typing import Any

from orvix_core.db import new_id, now_ms
from orvix_core.schemas import Conversation, Role, Turn

_TITLE_CHARS = 80


def _conversation(row: sqlite3.Row) -> Conversation:
    return Conversation.model_validate(dict(row))


def _turn(row: sqlite3.Row) -> Turn:
    d = dict(row)
    for col in ("tool_calls", "gen_params"):
        if d[col] is not None:
            d[col] = json.loads(d[col])
    return Turn.model_validate(d)


def create_conversation(
    conn: sqlite3.Connection, *, title: str | None, learn: bool
) -> Conversation:
    now = now_ms()
    with conn:
        row = conn.execute(
            "INSERT INTO conversations (id, title, learn, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?) RETURNING *",
            (new_id(), title, int(learn), now, now),
        ).fetchone()
    return _conversation(row)


def list_conversations(conn: sqlite3.Connection) -> list[Conversation]:
    rows = conn.execute("SELECT * FROM conversations ORDER BY updated_at DESC").fetchall()
    return [_conversation(r) for r in rows]


def get_conversation(conn: sqlite3.Connection, conversation_id: str) -> Conversation | None:
    row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
    return _conversation(row) if row else None


def update_conversation(
    conn: sqlite3.Connection, conversation_id: str, changes: dict[str, Any]
) -> Conversation | None:
    sets = {k: changes[k] for k in ("title", "learn") if k in changes}
    if "learn" in sets:
        sets["learn"] = int(sets["learn"])
    sets["updated_at"] = now_ms()
    with conn:
        row = conn.execute(
            f"UPDATE conversations SET {', '.join(f'{k} = ?' for k in sets)}"
            " WHERE id = ? RETURNING *",
            (*sets.values(), conversation_id),
        ).fetchone()
    return _conversation(row) if row else None


def delete_conversation(conn: sqlite3.Connection, conversation_id: str) -> bool:
    with conn:
        cur = conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
    return cur.rowcount > 0


def list_turns(conn: sqlite3.Connection, conversation_id: str) -> list[Turn]:
    rows = conn.execute(
        "SELECT * FROM turns WHERE conversation_id = ? ORDER BY created_at, rowid",
        (conversation_id,),
    ).fetchall()
    return [_turn(r) for r in rows]


def get_turn(conn: sqlite3.Connection, turn_id: str) -> Turn | None:
    row = conn.execute("SELECT * FROM turns WHERE id = ?", (turn_id,)).fetchone()
    return _turn(row) if row else None


def latest_turn_id(conn: sqlite3.Connection, conversation_id: str) -> str | None:
    row = conn.execute(
        "SELECT id FROM turns WHERE conversation_id = ? ORDER BY created_at DESC, rowid DESC"
        " LIMIT 1",
        (conversation_id,),
    ).fetchone()
    return row["id"] if row else None


def insert_turn(
    conn: sqlite3.Connection,
    *,
    turn_id: str,
    conversation_id: str,
    parent_turn_id: str | None,
    role: Role,
    content: str,
    model_id: str | None = None,
    gen_params: dict[str, Any] | None = None,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
    finish_reason: str | None = None,
) -> None:
    """Insert a turn and bump the conversation; the first user turn names an untitled chat."""
    now = now_ms()
    title = content[:_TITLE_CHARS] if role == "user" else None
    with conn:
        conn.execute(
            "INSERT INTO turns (id, conversation_id, parent_turn_id, role, content, model_id,"
            " gen_params, prompt_tokens, completion_tokens, finish_reason, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                turn_id,
                conversation_id,
                parent_turn_id,
                role,
                content,
                model_id,
                json.dumps(gen_params) if gen_params is not None else None,
                prompt_tokens,
                completion_tokens,
                finish_reason,
                now,
            ),
        )
        conn.execute(
            "UPDATE conversations SET updated_at = ?, title = COALESCE(title, ?) WHERE id = ?",
            (now, title, conversation_id),
        )
