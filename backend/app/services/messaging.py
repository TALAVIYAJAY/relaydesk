import uuid
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conversation, Message


async def persist_message(
    db: AsyncSession,
    conversation_id: uuid.UUID,
    sender_type: str,
    sender_id: uuid.UUID | None,
    sender_name: str,
    body: str,
    client_msg_id: str | None = None,
    event_type: str | None = None,
) -> tuple[Message, Message | None, bool]:
    """
    Persist a message to PostgreSQL before ACK/fan-out.
    Returns (message, optional_staff_joined_system_message, created_flag).
    Idempotent on (conversation_id, client_msg_id).
    """
    if client_msg_id:
        existing = await db.execute(
            select(Message).where(
                Message.conversation_id == conversation_id,
                Message.client_msg_id == client_msg_id,
            )
        )
        found = existing.scalar_one_or_none()
        if found:
            return found, None, False

    conv_res = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id).with_for_update()
    )
    conv = conv_res.scalar_one_or_none()
    if not conv:
        raise ValueError("Conversation not found")

    now = datetime.now(timezone.utc)
    staff_joined_msg: Message | None = None

    if sender_type == "staff" and sender_id and conv.last_staff_replier_id != sender_id:
        conv.last_seq += 1
        staff_joined_msg = Message(
            conversation_id=conv.id,
            seq=conv.last_seq,
            sender_type="system",
            sender_id=None,
            sender_name="System",
            body=f"{sender_name} started replying",
            event_type="staff_joined",
            created_at=now,
        )
        db.add(staff_joined_msg)
        conv.last_staff_replier_id = sender_id

    conv.last_seq += 1
    conv.updated_at = now
    if sender_type == "visitor":
        conv.unread_staff_count += 1
    elif sender_type == "staff":
        conv.unread_staff_count = 0

    msg = Message(
        conversation_id=conv.id,
        seq=conv.last_seq,
        sender_type=sender_type,
        sender_id=sender_id,
        sender_name=sender_name,
        body=body,
        client_msg_id=client_msg_id,
        event_type=event_type,
        created_at=now,
    )
    db.add(msg)
    return msg, staff_joined_msg, True
