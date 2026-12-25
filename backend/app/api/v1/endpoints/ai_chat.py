from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from app.api.dependencies import DB, Verified, csrf
from app.schemas.ai_chat import (
    ChatRequest,
    ChatResponse,
    ConversationCreate,
    ConversationOut,
    ConversationRename,
    MessageOut,
)
from app.services import ai_assistant_service as svc

router = APIRouter(prefix="/ai", tags=["AI"], dependencies=[Depends(csrf)])


@router.get("/conversations", response_model=list[ConversationOut])
def conversations(db: DB, user: Verified):
    return [ConversationOut.model_validate(c) for c in svc.list_conversations(db, user.id)]


@router.post("/conversations", response_model=ConversationOut, status_code=201)
def create_conversation(data: ConversationCreate, db: DB, user: Verified):
    return ConversationOut.model_validate(svc.create_conversation(db, user.id, data.title))


@router.get("/conversations/{conversation_id}", response_model=ConversationOut)
def get_conversation(conversation_id: UUID, db: DB, user: Verified):
    return ConversationOut.model_validate(svc.get_conversation(db, user.id, conversation_id))


@router.patch("/conversations/{conversation_id}", response_model=ConversationOut)
def rename_conversation(conversation_id: UUID, data: ConversationRename, db: DB, user: Verified):
    return ConversationOut.model_validate(
        svc.rename_conversation(db, user.id, conversation_id, data.title)
    )


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
def messages(conversation_id: UUID, db: DB, user: Verified, limit: int = Query(200, ge=1, le=500)):
    return [
        MessageOut.model_validate(m)
        for m in svc.list_messages(db, user.id, conversation_id, limit=limit)
    ]


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: UUID, db: DB, user: Verified):
    svc.delete_conversation(db, user.id, conversation_id)


@router.post("/chat", response_model=ChatResponse)
def chat(data: ChatRequest, request: Request, db: DB, user: Verified):
    return svc.chat(
        db,
        request.app.state.ai,
        user_id=user.id,
        message=data.message,
        conversation_id=data.conversation_id,
    )
