import logging
import uuid
from email.message import EmailMessage

import aiosmtplib
from arq.connections import RedisSettings
from sqlalchemy import select

from app.config import get_settings
from app.db import AsyncSessionLocal
from app.models import Conversation, Message

logger = logging.getLogger("relaydesk.worker")
settings = get_settings()


async def send_transcript_email(ctx: dict, conversation_id: str) -> str:
    """
    Background job to email a resolved conversation transcript to the visitor.
    Idempotent: checks conversation.transcript_sent before sending.
    """
    conv_uuid = uuid.UUID(conversation_id)
    async with AsyncSessionLocal() as db:
        conv_res = await db.execute(
            select(Conversation).where(Conversation.id == conv_uuid).with_for_update()
        )
        conv = conv_res.scalar_one_or_none()
        if not conv:
            return "missing"
        if conv.transcript_sent:
            return "already_sent"
        if not conv.visitor_email:
            return "no_email"

        msgs = (
            await db.execute(
                select(Message)
                .where(Message.conversation_id == conv.id, Message.sender_type != "system")
                .order_by(Message.seq.asc())
            )
        ).scalars().all()

        lines = [
            f"Hello {conv.visitor_name or 'there'},",
            "",
            "Here is the transcript of your support conversation:",
            "-" * 50,
        ]
        for m in msgs:
            ts = m.created_at.strftime("%Y-%m-%d %H:%M:%S UTC")
            lines.append(f"[{ts}] {m.sender_name}: {m.body}")
        lines.extend(["-" * 50, "Thank you for reaching out!"])

        email = EmailMessage()
        email["From"] = settings.smtp_from
        email["To"] = conv.visitor_email
        email["Subject"] = f"Your Support Transcript ({conv.id})"
        email.set_content("\n".join(lines))

        await aiosmtplib.send(
            email,
            hostname=settings.smtp_host,
            port=settings.smtp_port,
        )

        conv.transcript_sent = True
        await db.commit()
        logger.info("Sent transcript email for conversation %s to %s", conv.id, conv.visitor_email)
        return "sent"


class WorkerSettings:
    functions = [send_transcript_email]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    max_tries = 5
    retry_jobs = True
