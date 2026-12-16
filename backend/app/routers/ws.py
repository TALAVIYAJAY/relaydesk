import json
import uuid
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from redis.exceptions import RedisError
from sqlalchemy import select

from app.config import get_settings
from app.db import AsyncSessionLocal
from app.models import Conversation, Inbox, Message, User
from app.realtime import hub
from app.redis_client import get_redis
from app.schemas import MessageOut
from app.security import (
    check_rate_limit,
    decode_staff_token,
    decode_visitor_token,
    get_accessible_inbox_ids,
    user_can_access_inbox,
)
from app.services.messaging import persist_message

router = APIRouter(tags=["ws"])
settings = get_settings()


@router.websocket("/ws/visitor")
async def visitor_ws(websocket: WebSocket, token: str):
    try:
        claims = decode_visitor_token(token)
        conv_id = uuid.UUID(claims["conversation_id"])
        inbox_id = uuid.UUID(claims["inbox_id"])
        visitor_session_id = uuid.UUID(claims["sub"])
    except Exception:
        await websocket.close(code=4401)
        return

    async with AsyncSessionLocal() as db:
        conv = await db.get(Conversation, conv_id)
        if not conv or conv.visitor_session_id != visitor_session_id:
            await websocket.close(code=4403)
            return
        visitor_name = conv.visitor_name or "Visitor"

    await websocket.accept()
    channel = f"conv:{conv_id}"
    hub.subscribe(channel, websocket)

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "error", "detail": "Invalid JSON"})
                continue

            ev_type = data.get("type")
            if ev_type == "ping":
                await websocket.send_json({"type": "pong"})

            elif ev_type == "sync":
                after_seq = max(0, int(data.get("after_seq", 0)))
                async with AsyncSessionLocal() as db:
                    rows = (
                        await db.execute(
                            select(Message)
                            .where(
                                Message.conversation_id == conv_id,
                                Message.seq > after_seq,
                                Message.sender_type != "system",
                            )
                            .order_by(Message.seq.asc())
                        )
                    ).scalars().all()
                await websocket.send_json(
                    {
                        "type": "sync.messages",
                        "messages": [MessageOut.model_validate(m).model_dump(mode="json") for m in rows],
                    }
                )

            elif ev_type == "typing":
                is_typing = bool(data.get("is_typing", False))
                try:
                    await get_redis().publish(
                        f"staff:inbox:{inbox_id}",
                        json.dumps(
                            {
                                "type": "typing",
                                "conversation_id": str(conv_id),
                                "sender_type": "visitor",
                                "is_typing": is_typing,
                            }
                        ),
                    )
                except RedisError:
                    pass

            elif ev_type == "message.send":
                body = str(data.get("body", "")).strip()
                client_msg_id = data.get("client_msg_id")
                if not body or len(body) > settings.max_message_length:
                    await websocket.send_json({"type": "error", "detail": "Invalid message length"})
                    continue
                try:
                    await check_rate_limit(f"rl:visitor_msg:{conv_id}", limit=60, window_seconds=60)
                except Exception:
                    await websocket.send_json({"type": "error", "detail": "Rate limit exceeded"})
                    continue

                async with AsyncSessionLocal() as db:
                    msg, _, created = await persist_message(
                        db=db,
                        conversation_id=conv_id,
                        sender_type="visitor",
                        sender_id=visitor_session_id,
                        sender_name=visitor_name,
                        body=body,
                        client_msg_id=str(client_msg_id)[:64] if client_msg_id else None,
                    )
                    await db.commit()
                    await db.refresh(msg)

                msg_out = MessageOut.model_validate(msg).model_dump(mode="json")
                await websocket.send_json(
                    {
                        "type": "message.ack",
                        "client_msg_id": client_msg_id,
                        "message": msg_out,
                    }
                )
                if created:
                    try:
                        r = get_redis()
                        await r.publish(channel, json.dumps({"type": "message.new", "message": msg_out}))
                        await r.publish(
                            f"staff:inbox:{inbox_id}",
                            json.dumps({"type": "message.new", "inbox_id": str(inbox_id), "message": msg_out}),
                        )
                    except RedisError:
                        pass
    except WebSocketDisconnect:
        pass
    finally:
        hub.unsubscribe(channel, websocket)


@router.websocket("/ws/staff")
async def staff_ws(websocket: WebSocket, token: str):
    try:
        claims = decode_staff_token(token)
        user_id = uuid.UUID(claims["sub"])
    except Exception:
        await websocket.close(code=4401)
        return

    subscribed_channels: list[str] = []
    async with AsyncSessionLocal() as db:
        user = await db.get(User, user_id)
        if not user or not user.is_active:
            await websocket.close(code=4403)
            return
        allowed = await get_accessible_inbox_ids(db, user)
        if allowed is None:
            inbox_ids = list((await db.execute(select(Inbox.id))).scalars().all())
        else:
            inbox_ids = list(allowed)
        subscribed_channels = [f"staff:inbox:{iid}" for iid in inbox_ids]

    await websocket.accept()
    for ch in subscribed_channels:
        hub.subscribe(ch, websocket)

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "error", "detail": "Invalid JSON"})
                continue

            ev_type = data.get("type")
            if ev_type == "ping":
                await websocket.send_json({"type": "pong"})

            elif ev_type == "subscribe_inbox":
                try:
                    iid = uuid.UUID(str(data.get("inbox_id")))
                except ValueError:
                    continue
                async with AsyncSessionLocal() as db:
                    u = await db.get(User, user_id)
                    if u and u.is_active and await user_can_access_inbox(db, u, iid):
                        ch = f"staff:inbox:{iid}"
                        if ch not in subscribed_channels:
                            subscribed_channels.append(ch)
                            hub.subscribe(ch, websocket)
                    else:
                        await websocket.send_json({"type": "error", "detail": "Forbidden inbox"})

            elif ev_type == "typing":
                try:
                    conv_id = uuid.UUID(str(data.get("conversation_id")))
                except ValueError:
                    continue
                is_typing = bool(data.get("is_typing", False))
                async with AsyncSessionLocal() as db:
                    u = await db.get(User, user_id)
                    conv = await db.get(Conversation, conv_id)
                    if not u or not conv or not await user_can_access_inbox(db, u, conv.inbox_id):
                        await websocket.send_json({"type": "error", "detail": "Forbidden"})
                        continue
                try:
                    await get_redis().publish(
                        f"conv:{conv_id}",
                        json.dumps(
                            {
                                "type": "typing",
                                "conversation_id": str(conv_id),
                                "sender_type": "staff",
                                "sender_name": u.name,
                                "is_typing": is_typing,
                            }
                        ),
                    )
                except RedisError:
                    pass

            elif ev_type == "message.send":
                try:
                    conv_id = uuid.UUID(str(data.get("conversation_id")))
                except ValueError:
                    await websocket.send_json({"type": "error", "detail": "Invalid conversation_id"})
                    continue

                body = str(data.get("body", "")).strip()
                client_msg_id = data.get("client_msg_id")
                if not body or len(body) > settings.max_message_length:
                    await websocket.send_json({"type": "error", "detail": "Invalid message length"})
                    continue

                async with AsyncSessionLocal() as db:
                    u = await db.get(User, user_id)
                    conv = await db.get(Conversation, conv_id)
                    if not u or not u.is_active or not conv or not await user_can_access_inbox(db, u, conv.inbox_id):
                        await websocket.send_json({"type": "error", "detail": "Forbidden"})
                        continue

                    inbox_id = conv.inbox_id
                    msg, joined_msg, created = await persist_message(
                        db=db,
                        conversation_id=conv_id,
                        sender_type="staff",
                        sender_id=u.id,
                        sender_name=u.name,
                        body=body,
                        client_msg_id=str(client_msg_id)[:64] if client_msg_id else None,
                    )
                    await db.commit()
                    await db.refresh(msg)
                    if joined_msg:
                        await db.refresh(joined_msg)

                msg_out = MessageOut.model_validate(msg).model_dump(mode="json")
                await websocket.send_json(
                    {
                        "type": "message.ack",
                        "client_msg_id": client_msg_id,
                        "message": msg_out,
                    }
                )
                if created:
                    try:
                        r = get_redis()
                        if joined_msg:
                            joined_out = MessageOut.model_validate(joined_msg).model_dump(mode="json")
                            await r.publish(
                                f"staff:inbox:{inbox_id}",
                                json.dumps(
                                    {"type": "message.new", "inbox_id": str(inbox_id), "message": joined_out}
                                ),
                            )
                        await r.publish(f"conv:{conv_id}", json.dumps({"type": "message.new", "message": msg_out}))
                        await r.publish(
                            f"staff:inbox:{inbox_id}",
                            json.dumps({"type": "message.new", "inbox_id": str(inbox_id), "message": msg_out}),
                        )
                    except RedisError:
                        pass
    except WebSocketDisconnect:
        pass
    finally:
        hub.unsubscribe_all(websocket, subscribed_channels)
