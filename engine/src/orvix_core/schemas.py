from typing import Any, Literal

from pydantic import BaseModel

Role = Literal["system", "user", "assistant", "tool"]


class Conversation(BaseModel):
    id: str
    project_id: str | None
    title: str | None
    learn: bool
    created_at: int
    updated_at: int


class Turn(BaseModel):
    id: str
    conversation_id: str
    parent_turn_id: str | None
    role: Role
    content: str
    tool_calls: list[dict[str, Any]] | None
    model_id: str | None
    adapter_id: str | None
    gen_params: dict[str, Any] | None
    prompt_tokens: int | None
    completion_tokens: int | None
    finish_reason: str | None
    created_at: int
