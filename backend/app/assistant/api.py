"""Conversational AI assistant API."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.assistant.schemas import AssistantChatRequest, AssistantChatResponse
from app.assistant.service import AssistantService
from app.deps import get_db
from app.orchestration.auth import Principal, get_current_principal

router = APIRouter(prefix="/api/v1/assistant", tags=["assistant"])


@router.post("/chat", response_model=AssistantChatResponse)
async def chat(
    payload: AssistantChatRequest,
    session: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    return await AssistantService(session).chat(payload, principal)
