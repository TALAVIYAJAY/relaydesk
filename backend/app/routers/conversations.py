import json
import uuid
from datetime import datetime, timezone

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import APIRouter, Depends, HTTPException, Query, status
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.models import Conversation, Message, User
from app.redis_client import get_redis
from app.schemas import (
    ConversationOut,
    ConversationStatusUpdate,
    MessageCreate,
    MessageOut,
    TransferRequest,
)
from app.security import get_accessible_inbox_ids, get_current_user, user_can_access_inbox
from app.services.assignment import _add_system_event, drain_unassigned_queue
from app.services.messaging import persist_message

router = APIRouter(prefix="/api/conversations", tags=["conversations"])
settings = get_settings()


async def _conv_to_out(db: AsyncSession, conv: Conversation) -> ConversationOut:
    agent_name = None
    if conv.assigned_agent_id:
        agent = await db.get(User, conv.assigned_agent_id)
        agent_name = agent.name if agent else None
    return ConversationOut(
        id=conv.id,
        inbox_id=conv.inbox_id,
        assigned_agent_id=conv.assigned_agent_id,
        assigned_agent_name=agent_name,
        visitor_name=conv.visitor_name,
        visitor_email=conv.visitor_email,
        prechat_answers=conv.prechat_answers or {},
        status=conv.status,
        last_seq=conv.last_seq,
        unread_staff_count=conv.unread_staff_count,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        resolved_at=conv.resolved_at,
    )


async def _enqueue_transcript_job(conversation_id: uuid.UUID) -> None:
    try:
        pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        await pool.enqueue_job(
            "send_transcript_email",
            str(conversation_id),
            _job_id=f"transcript:{conversation_id}",
        )
        await pool.aclose()
    except Exception:
        pass


@router.get("", response_model=list[ConversationOut])
async def list_conversations(
    view: str = Query(default="all", pattern="^(mine|unassigned|all)$"),
    inbox_id: uuid.UUID | None = Query(default=None),
    conv_status: str | None = Query(default=None, alias="status", pattern="^(open|pending|resolved)$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    allowed = await get_accessible_inbox_ids(db, user)
    stmt = select(Conversation).order_by(Conversation.updated_at.desc())

    if allowed is not None:
        if not allowed:
            return []
        stmt = stmt.where(Conversation.inbox_id.in_(allowed))

    if inbox_id is not None:
        if allowed is not None and inbox_id not in allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to this inbox")
        stmt = stmt.where(Conversation.inbox_id == inbox_id)

    if view == "mine":
        stmt = stmt.where(Conversation.assigned_agent_id == user.id)
    elif view == "unassigned":
        stmt = stmt.where(Conversation.assigned_agent_id.is_(None))

    if conv_status is not None:
        stmt = stmt.where(Conversation.status == conv_status)

    rows = (await db.execute(stmt.offset(offset).limit(limit))).scalars().all()

    agent_ids = {c.assigned_agent_id for c in rows if c.assigned_agent_id}
    agents_map: dict[uuid.UUID, str] = {}
    if agent_ids:
        agents = (await db.execute(select(User).where(User.id.in_(agent_ids)))).scalars().all()
        agents_map = {a.id: a.name for a in agents}

    return [
        ConversationOut(
            id=c.id,
            inbox_id=c.inbox_id,
            assigned_agent_id=c.assigned_agent_id,
            assigned_agent_name=agents_map.get(c.assigned_agent_id) if c.assigned_agent_id else None,
            visitor_name=c.visitor_name,
            visitor_email=c.visitor_email,
            prechat_answers=c.prechat_answers or {},
            status=c.status,
            last_seq=c.last_seq,
            unread_staff_count=c.unread_staff_count,
            created_at=c.created_at,
            updated_at=c.updated_at,
            resolved_at=c.resolved_at,
        )
        for c in rows
    ]


@router.get("/{conversation_id}")
async def get_conversation(
    conversation_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    if not await user_can_access_inbox(db, user, conv.inbox_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to this inbox")

    msgs = (
        await db.execute(
            select(Message)
            .where(Message.conversation_id == conv.id)
            .order_by(Message.seq.asc())
        )
    ).scalars().all()

    return {
        "conversation": await _conv_to_out(db, conv),
        "messages": [MessageOut.model_validate(m) for m in msgs],
    }


@router.post("/{conversation_id}/messages", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
async def send_staff_message(
    conversation_id: uuid.UUID,
    payload: MessageCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    if not await user_can_access_inbox(db, user, conv.inbox_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to this inbox")

    msg, joined_msg, created = await persist_message(
        db=db,
        conversation_id=conv.id,
        sender_type="staff",
        sender_id=user.id,
        sender_name=user.name,
        body=payload.body,
        client_msg_id=payload.client_msg_id,
    )
    await db.commit()
    await db.refresh(msg)
    if joined_msg:
        await db.refresh(joined_msg)

    if created:
        msg_out = MessageOut.model_validate(msg).model_dump(mode="json")
        try:
            r = get_redis()
            if joined_msg:
                joined_out = MessageOut.model_validate(joined_msg).model_dump(mode="json")
                await r.publish(
                    f"staff:inbox:{conv.inbox_id}",
                    json.dumps({"type": "message.new", "inbox_id": str(conv.inbox_id), "message": joined_out}),
                )
            await r.publish(f"conv:{conv.id}", json.dumps({"type": "message.new", "message": msg_out}))
            await r.publish(
                f"staff:inbox:{conv.inbox_id}",
                json.dumps({"type": "message.new", "inbox_id": str(conv.inbox_id), "message": msg_out}),
            )
        except RedisError:
            pass

    return MessageOut.model_validate(msg)


@router.post("/{conversation_id}/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_conversation_read(
    conversation_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    if not await user_can_access_inbox(db, user, conv.inbox_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to this inbox")
    conv.unread_staff_count = 0
    await db.commit()


@router.post("/{conversation_id}/transfer", response_model=ConversationOut)
async def transfer_conversation(
    conversation_id: uuid.UUID,
    payload: TransferRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    if not await user_can_access_inbox(db, user, conv.inbox_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to this inbox")

    target = await db.get(User, payload.target_user_id)
    if not target or not target.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target staff user not found")
    if not await user_can_access_inbox(db, target, conv.inbox_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Target user does not have access to this inbox",
        )

    conv.assigned_agent_id = target.id
    note_part = f" — Note: {payload.note.strip()}" if payload.note and payload.note.strip() else ""
    sys_msg = await _add_system_event(
        db,
        conv,
        "transferred",
        f"Transferred to {target.name} by {user.name}{note_part}",
    )
    await db.commit()
    await db.refresh(conv)
    await db.refresh(sys_msg)

    try:
        r = get_redis()
        sys_out = MessageOut.model_validate(sys_msg).model_dump(mode="json")
        await r.publish(
            f"staff:inbox:{conv.inbox_id}",
            json.dumps(
                {
                    "type": "conversation.transferred",
                    "conversation_id": str(conv.id),
                    "inbox_id": str(conv.inbox_id),
                    "assigned_agent_id": str(target.id),
                    "assigned_agent_name": target.name,
                    "message": sys_out,
                }
            ),
        )
    except RedisError:
        pass

    return await _conv_to_out(db, conv)


@router.patch("/{conversation_id}/status", response_model=ConversationOut)
async def update_conversation_status(
    conversation_id: uuid.UUID,
    payload: ConversationStatusUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    if not await user_can_access_inbox(db, user, conv.inbox_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to this inbox")

    prev_status = conv.status
    conv.status = payload.status
    sys_msg: Message | None = None

    if payload.status == "resolved" and prev_status != "resolved":
        conv.resolved_at = datetime.now(timezone.utc)
        sys_msg = await _add_system_event(db, conv, "resolved", f"Marked resolved by {user.name}")
    elif prev_status == "resolved" and payload.status in ("open", "pending"):
        conv.resolved_at = None
        sys_msg = await _add_system_event(db, conv, "reopened", f"Reopened by {user.name}")

    drained = []
    if payload.status == "resolved":
        drained = await drain_unassigned_queue(db, {conv.inbox_id})

    await db.commit()
    await db.refresh(conv)
    if sys_msg:
        await db.refresh(sys_msg)

    if payload.status == "resolved" and conv.visitor_email and not conv.transcript_sent:
        await _enqueue_transcript_job(conv.id)

    try:
        r = get_redis()
        event = {
            "type": "conversation.updated",
            "conversation_id": str(conv.id),
            "inbox_id": str(conv.inbox_id),
            "status": conv.status,
        }
        if sys_msg:
            event["message"] = MessageOut.model_validate(sys_msg).model_dump(mode="json")
        await r.publish(f"staff:inbox:{conv.inbox_id}", json.dumps(event))

        for d_conv, d_agent, d_msg in drained:
            await r.publish(
                f"staff:inbox:{d_conv.inbox_id}",
                json.dumps(
                    {
                        "type": "conversation.assigned",
                        "conversation_id": str(d_conv.id),
                        "inbox_id": str(d_conv.inbox_id),
                        "assigned_agent_id": str(d_agent.id),
                        "assigned_agent_name": d_agent.name,
                        "system_message": MessageOut.model_validate(d_msg).model_dump(mode="json"),
                    }
                ),
            )
    except RedisError:
        pass

    return await _conv_to_out(db, conv)
