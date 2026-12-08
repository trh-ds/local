"""Conversation history. Sync handlers: SQLite blocks, so FastAPI runs them in its threadpool."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from orvix_core.schemas import Conversation, Turn
from orvix_engine.deps import EngineDep
from orvix_engine.store.repositories import conversations as repo

router = APIRouter(prefix="/orvix/conversations", tags=["conversations"])


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    learn: bool = True


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    learn: bool = True


@router.post("", status_code=201)
def create_conversation(body: ConversationCreate, engine: EngineDep) -> Conversation:
    return repo.create_conversation(engine.db.conn, title=body.title, learn=body.learn)


@router.get("")
def list_conversations(engine: EngineDep) -> list[Conversation]:
    return repo.list_conversations(engine.db.conn)


@router.get("/{conversation_id}")
def get_conversation(conversation_id: str, engine: EngineDep) -> Conversation:
    if (conv := repo.get_conversation(engine.db.conn, conversation_id)) is None:
        raise HTTPException(404, "conversation not found")
    return conv


@router.patch("/{conversation_id}")
def update_conversation(
    conversation_id: str, body: ConversationUpdate, engine: EngineDep
) -> Conversation:
    changes = body.model_dump(exclude_unset=True)
    if (conv := repo.update_conversation(engine.db.conn, conversation_id, changes)) is None:
        raise HTTPException(404, "conversation not found")
    return conv


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: str, engine: EngineDep) -> None:
    if not repo.delete_conversation(engine.db.conn, conversation_id):
        raise HTTPException(404, "conversation not found")


@router.get("/{conversation_id}/turns")
def list_turns(conversation_id: str, engine: EngineDep) -> list[Turn]:
    conn = engine.db.conn
    if repo.get_conversation(conn, conversation_id) is None:
        raise HTTPException(404, "conversation not found")
    return repo.list_turns(conn, conversation_id)
