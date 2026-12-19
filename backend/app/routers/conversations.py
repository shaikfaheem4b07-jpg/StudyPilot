"""Conversations and streaming chat over selected documents."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, func, or_, select

from app.ai.chat_service import plan_chat_answer, sse_event, stream_provider_answer, token_pieces
from app.ai.errors import ProviderError
from app.ai.service import resolve_chat, to_app_error
from app.ai.types import ChatMessage
from app.audit import record_audit
from app.db import utcnow
from app.deps import CurrentAuth, DbSession, get_owned_or_404
from app.errors import AppError
from app.models import Conversation, ConversationDocument, Document, Message
from app.rag.answering import AnswerResult
from app.schemas import (
    CitationOut,
    ConversationCreateRequest,
    ConversationDetailOut,
    ConversationListOut,
    ConversationOut,
    ConversationUpdateRequest,
    MessageCreateRequest,
    MessageOut,
)

router = APIRouter(prefix="/conversations", tags=["conversations"])

STREAM_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def _document_ids(db, conversation_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        db.execute(
            select(ConversationDocument.document_id)
            .where(ConversationDocument.conversation_id == conversation_id)
            .order_by(ConversationDocument.document_id)
        ).scalars()
    )


def _validate_documents(db, owner_id: uuid.UUID, document_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    ordered: list[uuid.UUID] = []
    for document_id in document_ids:
        if document_id not in ordered:
            get_owned_or_404(db, Document, document_id, owner_id)
            ordered.append(document_id)
    return ordered


def _conversation_out(conversation: Conversation, document_ids: list[uuid.UUID]) -> ConversationOut:
    return ConversationOut(
        id=conversation.id,
        title=conversation.title,
        document_ids=document_ids,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    )


def _message_out(message: Message) -> MessageOut:
    return MessageOut(
        id=message.id,
        role=message.role,
        content=message.content,
        provider=message.provider,
        model=message.model,
        citations=[CitationOut(**c) for c in (message.citations or [])],
        flags=list(message.flags or []),
        created_at=message.created_at,
    )


def _complete_events(answer: AnswerResult, message_id: uuid.UUID):
    yield sse_event(
        "meta",
        {
            "mode": answer.mode,
            "provider": answer.provider,
            "model": answer.model,
            "flags": answer.flags,
            "citations": answer.citations,
        },
    )
    for piece in token_pieces(answer.content):
        yield sse_event("token", {"text": piece})
    yield sse_event(
        "done",
        {
            "message_id": str(message_id),
            "citations": answer.citations,
            "flags": answer.flags,
            "provider": answer.provider,
            "model": answer.model,
        },
    )


@router.post("", status_code=201, response_model=ConversationDetailOut)
def create_conversation(payload: ConversationCreateRequest, auth: CurrentAuth, db: DbSession):
    document_ids = _validate_documents(db, auth.user.id, payload.document_ids)
    conversation = Conversation(owner_id=auth.user.id, title=payload.title or "New conversation")
    db.add(conversation)
    db.flush()
    for document_id in document_ids:
        db.add(ConversationDocument(conversation_id=conversation.id, document_id=document_id))
    record_audit(
        db,
        "conversation.create",
        actor_user_id=auth.user.id,
        entity_type="conversation",
        entity_id=conversation.id,
    )
    db.commit()
    return ConversationDetailOut(
        **_conversation_out(conversation, document_ids).model_dump(), messages=[]
    )


@router.get("", response_model=ConversationListOut)
def list_conversations(
    auth: CurrentAuth,
    db: DbSession,
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    filters = [Conversation.owner_id == auth.user.id]
    if q and q.strip():
        escaped = q.strip()[:100].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        message_match = (
            select(Message.id)
            .where(Message.conversation_id == Conversation.id, Message.content.ilike(pattern, escape="\\"))
            .exists()
        )
        filters.append(or_(Conversation.title.ilike(pattern, escape="\\"), message_match))
    total = db.execute(select(func.count()).select_from(Conversation).where(*filters)).scalar_one()
    conversations = list(
        db.execute(
            select(Conversation)
            .where(*filters)
            .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
            .limit(limit)
            .offset(offset)
        ).scalars()
    )
    items = [
        _conversation_out(conversation, _document_ids(db, conversation.id))
        for conversation in conversations
    ]
    return ConversationListOut(items=items, total=total, limit=limit, offset=offset)


@router.get("/{conversation_id}", response_model=ConversationDetailOut)
def get_conversation(conversation_id: uuid.UUID, auth: CurrentAuth, db: DbSession):
    conversation = get_owned_or_404(db, Conversation, conversation_id, auth.user.id)
    messages = list(
        db.execute(
            select(Message)
            .where(Message.conversation_id == conversation.id)
            .order_by(Message.ordinal)
        ).scalars()
    )
    return ConversationDetailOut(
        **_conversation_out(conversation, _document_ids(db, conversation.id)).model_dump(),
        messages=[_message_out(m) for m in messages],
    )


@router.patch("/{conversation_id}", response_model=ConversationOut)
def update_conversation(
    conversation_id: uuid.UUID, payload: ConversationUpdateRequest, auth: CurrentAuth, db: DbSession
):
    conversation = get_owned_or_404(db, Conversation, conversation_id, auth.user.id)
    if payload.title:
        conversation.title = payload.title
    if payload.document_ids is not None:
        document_ids = _validate_documents(db, auth.user.id, payload.document_ids)
        db.execute(
            delete(ConversationDocument).where(
                ConversationDocument.conversation_id == conversation.id
            )
        )
        for document_id in document_ids:
            db.add(ConversationDocument(conversation_id=conversation.id, document_id=document_id))
    conversation.updated_at = utcnow()
    record_audit(
        db,
        "conversation.update",
        actor_user_id=auth.user.id,
        entity_type="conversation",
        entity_id=conversation.id,
    )
    db.commit()
    return _conversation_out(conversation, _document_ids(db, conversation.id))


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: uuid.UUID, auth: CurrentAuth, db: DbSession):
    conversation = get_owned_or_404(db, Conversation, conversation_id, auth.user.id)
    record_audit(
        db,
        "conversation.delete",
        actor_user_id=auth.user.id,
        entity_type="conversation",
        entity_id=conversation.id,
    )
    db.delete(conversation)
    db.commit()
    return None


@router.post("/{conversation_id}/messages")
def post_message(
    conversation_id: uuid.UUID,
    payload: MessageCreateRequest,
    request: Request,
    auth: CurrentAuth,
    db: DbSession,
):
    runtime = request.app.state.ai_runtime
    settings = runtime.settings
    conversation = get_owned_or_404(db, Conversation, conversation_id, auth.user.id)
    document_ids = _document_ids(db, conversation.id)

    existing = list(
        db.execute(
            select(Message).where(Message.conversation_id == conversation.id).order_by(Message.ordinal)
        ).scalars()
    )
    previous_user = next((m for m in reversed(existing) if m.role == "user"), None)
    next_ordinal = (existing[-1].ordinal + 1) if existing else 0
    history = [ChatMessage(role=m.role, content=m.content) for m in existing]

    # Resolve the provider before saving anything: a bad profile id is an error.
    resolution = resolve_chat(db, settings, auth.user.id, payload.ai_profile_id)

    now = utcnow()
    user_message = Message(
        conversation_id=conversation.id,
        owner_id=auth.user.id,
        ordinal=next_ordinal,
        role="user",
        content=payload.content,
    )
    db.add(user_message)
    conversation.updated_at = now
    db.commit()

    try:
        plan = plan_chat_answer(
            runtime,
            db,
            owner_id=auth.user.id,
            resolution=resolution,
            document_ids=document_ids,
            question=payload.content,
            previous_question=previous_user.content if previous_user is not None else None,
            history=history,
        )
    except ProviderError as exc:
        db.delete(user_message)
        db.commit()
        raise to_app_error(exc)
    except AppError:
        db.delete(user_message)
        db.commit()
        raise

    if plan.mode == "complete":
        answer = plan.answer
        assert answer is not None
        assistant_message = Message(
            conversation_id=conversation.id,
            owner_id=auth.user.id,
            ordinal=next_ordinal + 1,
            role="assistant",
            content=answer.content,
            provider=answer.provider,
            model=answer.model,
            citations=answer.citations,
            flags=answer.flags,
        )
        db.add(assistant_message)
        db.commit()
        return StreamingResponse(
            _complete_events(answer, assistant_message.id),
            media_type="text/event-stream",
            headers=STREAM_HEADERS,
        )

    assert plan.provider_plan is not None
    return StreamingResponse(
        stream_provider_answer(
            plan.provider_plan,
            request.app.state.session_factory,
            conversation_id=conversation.id,
            owner_id=auth.user.id,
            assistant_ordinal=next_ordinal + 1,
        ),
        media_type="text/event-stream",
        headers=STREAM_HEADERS,
    )
