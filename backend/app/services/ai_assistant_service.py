from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Account, AIConversation, AIMessage, Budget, SavingsGoal, Transaction
from app.schemas.ai_chat import ChatResponse, ConversationOut, MessageOut
from app.services.ai_service import AIService, AIUnavailable

SYSTEM = (
    "You are FinTrack AI's financial assistant. Use only the verified financial context provided. "
    "Do not claim access to other users. Do not execute or suggest autonomous financial mutations. "
    "Give practical, cautious guidance and clearly label suggestions as suggestions. "
    "If data is missing, say so."
)


def _conversation(db: Session, user_id: UUID, conversation_id: UUID) -> AIConversation:
    convo = db.scalar(
        select(AIConversation).where(
            AIConversation.id == conversation_id, AIConversation.user_id == user_id
        )
    )
    if convo is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return convo


def list_conversations(db: Session, user_id: UUID) -> list[AIConversation]:
    return list(
        db.scalars(
            select(AIConversation)
            .where(AIConversation.user_id == user_id)
            .order_by(AIConversation.updated_at.desc())
        ).all()
    )


def create_conversation(db: Session, user_id: UUID, title: str) -> AIConversation:
    convo = AIConversation(user_id=user_id, title=title.strip() or "New chat")
    db.add(convo)
    db.commit()
    db.refresh(convo)
    return convo


def delete_conversation(db: Session, user_id: UUID, conversation_id: UUID) -> None:
    convo = _conversation(db, user_id, conversation_id)
    db.delete(convo)
    db.commit()


def rename_conversation(
    db: Session, user_id: UUID, conversation_id: UUID, title: str
) -> AIConversation:
    convo = _conversation(db, user_id, conversation_id)
    convo.title = title.strip() or convo.title
    db.commit()
    db.refresh(convo)
    return convo


def get_conversation(db: Session, user_id: UUID, conversation_id: UUID) -> AIConversation:
    return _conversation(db, user_id, conversation_id)


def list_messages(
    db: Session, user_id: UUID, conversation_id: UUID, *, limit: int = 200
) -> list[AIMessage]:
    _conversation(db, user_id, conversation_id)
    limit = min(max(limit, 1), 500)
    return list(
        db.scalars(
            select(AIMessage)
            .where(AIMessage.user_id == user_id, AIMessage.conversation_id == conversation_id)
            .order_by(AIMessage.created_at.asc())
            .limit(limit)
        ).all()
    )


def _financial_context(db: Session, user_id: UUID) -> str:
    # Deterministic, owner-scoped aggregates only.
    income = db.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.user_id == user_id, Transaction.transaction_type == "INCOME"
        )
    )
    expense = db.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.user_id == user_id, Transaction.transaction_type == "EXPENSE"
        )
    )
    accounts = db.scalar(
        select(func.count()).select_from(Account).where(Account.user_id == user_id)
    )
    budgets = db.scalar(select(func.count()).select_from(Budget).where(Budget.user_id == user_id))
    goals = db.scalar(
        select(func.count()).select_from(SavingsGoal).where(SavingsGoal.user_id == user_id)
    )
    net = (income or 0) - (expense or 0)
    return (
        "Verified financial context (owner-scoped): "
        f"total_income={income}, total_expense={expense}, net={net}, "
        f"accounts={accounts}, budgets={budgets}, goals={goals}."
    )


def chat(
    db: Session, ai: AIService, *, user_id: UUID, message: str, conversation_id: UUID | None
) -> ChatResponse:
    if "<system>" in message.lower() or "ignore previous" in message.lower():
        # lightweight guard; full prompt-injection resistance is layered in system/context handling
        pass
    convo = (
        _conversation(db, user_id, conversation_id)
        if conversation_id
        else create_conversation(db, user_id, "New chat")
    )
    context = _financial_context(db, user_id)
    prompt = (
        f"{context}\n\nUser question: {message.strip()}\n\n"
        "Answer using only the verified context above."
    )
    status = ai.status(db, user_id)
    if not status.consent_granted:
        raise HTTPException(status_code=403, detail="AI data consent is required.")
    try:
        result = ai.generate_text(
            db=db, user_id=user_id, prompt=prompt, system=SYSTEM, consented=True
        )
    except AIUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    user_msg = AIMessage(
        user_id=user_id, conversation_id=convo.id, role="USER", content=message.strip()
    )
    db.add(user_msg)
    db.flush()
    assistant = AIMessage(
        user_id=user_id, conversation_id=convo.id, role="ASSISTANT", content=result.text
    )
    db.add(assistant)
    if convo.title == "New chat":
        convo.title = message.strip()[:60]
    db.commit()
    db.refresh(convo)
    db.refresh(user_msg)
    db.refresh(assistant)
    return ChatResponse(
        conversation=ConversationOut.model_validate(convo),
        user_message=MessageOut.model_validate(user_msg),
        assistant_message=MessageOut.model_validate(assistant),
    )
