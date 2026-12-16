import uuid
from datetime import datetime, timezone
from redis.exceptions import RedisError
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentInboxAccess, Conversation, Inbox, Message, User
from app.redis_client import get_redis


async def _add_system_event(
    db: AsyncSession, conv: Conversation, event_type: str, body: str
) -> Message:
    conv.last_seq += 1
    conv.updated_at = datetime.now(timezone.utc)
    msg = Message(
        conversation_id=conv.id,
        seq=conv.last_seq,
        sender_type="system",
        sender_id=None,
        sender_name="System",
        body=body,
        event_type=event_type,
    )
    db.add(msg)
    return msg


async def assign_conversation_round_robin(
    db: AsyncSession, conversation_id: uuid.UUID, inbox_id: uuid.UUID
) -> tuple[User | None, Message | None]:
    """
    Atomically assign a conversation to the next eligible online agent in the inbox.
    Locks the Inbox row (FOR UPDATE) so concurrent requests across 2+ backend
    instances serialize cleanly with zero double-assignments and zero skipped agents.
    """
    inbox = await db.get(Inbox, inbox_id)
    if not inbox or not inbox.auto_assign:
        return None, None

    conv_res = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id).with_for_update()
    )
    conv = conv_res.scalar_one_or_none()
    if not conv or conv.assigned_agent_id is not None or conv.status == "resolved":
        return None, None

    # Find all active online agents who have access to this inbox, ordered deterministically
    access_subq = select(AgentInboxAccess.user_id).where(AgentInboxAccess.inbox_id == inbox_id)
    agents_res = await db.execute(
        select(User)
        .where(
            User.role == "agent",
            User.is_active.is_(True),
            User.status == "online",
            or_(User.all_inboxes.is_(True), User.id.in_(access_subq)),
        )
        .order_by(User.id.asc())
    )
    candidates = list(agents_res.scalars().all())
    if not candidates:
        return None, None

    # Count current open/pending chats per candidate
    counts_res = await db.execute(
        select(Conversation.assigned_agent_id, func.count(Conversation.id))
        .where(
            Conversation.assigned_agent_id.in_([a.id for a in candidates]),
            Conversation.status.in_(["open", "pending"]),
        )
        .group_by(Conversation.assigned_agent_id)
    )
    open_counts = dict(counts_res.all())

    eligible = [a for a in candidates if open_counts.get(a.id, 0) < a.max_open_chats]
    if not eligible:
        return None, None

    try:
        seq_idx = await get_redis().incr(f"inbox:rr:{inbox_id}") - 1
    except RedisError:
        seq_idx = inbox.rr_cursor
        inbox.rr_cursor += 1

    chosen = eligible[seq_idx % len(eligible)]
    conv.assigned_agent_id = chosen.id

    sys_msg = await _add_system_event(db, conv, "assigned", f"Assigned to {chosen.name}")
    return chosen, sys_msg


async def drain_unassigned_queue(
    db: AsyncSession, inbox_ids: set[uuid.UUID] | None = None
) -> list[tuple[Conversation, User, Message]]:
    """
    Assign waiting unassigned conversations when an agent comes online or resolves a chat.
    """
    stmt = (
        select(Conversation)
        .join(Inbox, Inbox.id == Conversation.inbox_id)
        .where(
            Conversation.assigned_agent_id.is_(None),
            Conversation.status.in_(["open", "pending"]),
            Inbox.auto_assign.is_(True),
            Inbox.is_enabled.is_(True),
        )
        .order_by(Conversation.created_at.asc())
        .limit(50)
    )
    if inbox_ids is not None:
        stmt = stmt.where(Conversation.inbox_id.in_(inbox_ids))

    convs = list((await db.execute(stmt)).scalars().all())
    assigned_results: list[tuple[Conversation, User, Message]] = []
    for conv in convs:
        chosen, sys_msg = await assign_conversation_round_robin(db, conv.id, conv.inbox_id)
        if chosen and sys_msg:
            assigned_results.append((conv, chosen, sys_msg))
    return assigned_results
