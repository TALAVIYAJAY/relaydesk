import json
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, status
from redis.exceptions import RedisError
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import AgentInboxAccess, Inbox, User
from app.redis_client import get_redis
from app.routers.auth import _user_to_out
from app.schemas import AgentCreate, AgentStatusUpdate, AgentUpdate, UserOut
from app.security import get_accessible_inbox_ids, get_current_user, hash_password, require_admin, user_can_access_inbox
from app.services.assignment import drain_unassigned_queue

router = APIRouter(prefix="/api/agents", tags=["agents"])


async def _publish_assignment_events(results) -> None:
    try:
        r = get_redis()
        for conv, agent, sys_msg in results:
            payload = json.dumps(
                {
                    "type": "conversation.assigned",
                    "conversation_id": str(conv.id),
                    "inbox_id": str(conv.inbox_id),
                    "assigned_agent_id": str(agent.id),
                    "assigned_agent_name": agent.name,
                    "system_message": {
                        "id": str(sys_msg.id),
                        "seq": sys_msg.seq,
                        "sender_type": "system",
                        "sender_name": sys_msg.sender_name,
                        "body": sys_msg.body,
                        "event_type": sys_msg.event_type,
                        "created_at": sys_msg.created_at.isoformat(),
                    },
                }
            )
            await r.publish(f"staff:inbox:{conv.inbox_id}", payload)
    except RedisError:
        pass


@router.get("", response_model=list[UserOut])
async def list_agents(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    users = (
        await db.execute(select(User).where(User.role == "agent").order_by(User.created_at.desc()))
    ).scalars().all()
    return [await _user_to_out(db, u) for u in users]


@router.get("/assignable", response_model=list[UserOut])
async def list_assignable_staff(
    inbox_id: uuid.UUID = Query(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not await user_can_access_inbox(db, user, inbox_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to this inbox")
    access_subq = select(AgentInboxAccess.user_id).where(AgentInboxAccess.inbox_id == inbox_id)
    users = (
        await db.execute(
            select(User).where(
                User.is_active.is_(True),
                or_(User.role == "admin", User.all_inboxes.is_(True), User.id.in_(access_subq)),
            )
        )
    ).scalars().all()
    return [await _user_to_out(db, u) for u in users]


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_agent(
    payload: AgentCreate, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    existing = await db.execute(select(User).where(User.email == payload.email.lower()))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    if payload.inbox_ids:
        valid_ids = set(
            (await db.execute(select(Inbox.id).where(Inbox.id.in_(payload.inbox_ids)))).scalars().all()
        )
        if len(valid_ids) != len(set(payload.inbox_ids)):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid inbox_id in list")

    agent = User(
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        name=payload.name,
        role="agent",
        is_active=True,
        all_inboxes=payload.all_inboxes,
        status="offline",
        max_open_chats=payload.max_open_chats,
    )
    db.add(agent)
    await db.flush()

    if not payload.all_inboxes:
        for iid in set(payload.inbox_ids):
            db.add(AgentInboxAccess(user_id=agent.id, inbox_id=iid))

    await db.commit()
    await db.refresh(agent)
    return await _user_to_out(db, agent)


@router.patch("/me/status", response_model=UserOut)
async def update_my_status(
    payload: AgentStatusUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user.status = payload.status
    results = []
    if payload.status == "online" and user.role == "agent":
        allowed = await get_accessible_inbox_ids(db, user)
        results = await drain_unassigned_queue(db, allowed)
    await db.commit()
    await db.refresh(user)
    if results:
        await _publish_assignment_events(results)
    return await _user_to_out(db, user)


@router.patch("/{agent_id}", response_model=UserOut)
async def update_agent(
    agent_id: uuid.UUID,
    payload: AgentUpdate,
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    agent = await db.get(User, agent_id)
    if not agent or agent.role != "agent":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

    if payload.name is not None:
        agent.name = payload.name
    if payload.password is not None:
        agent.password_hash = hash_password(payload.password)
    if payload.is_active is not None:
        agent.is_active = payload.is_active
    if payload.all_inboxes is not None:
        agent.all_inboxes = payload.all_inboxes
    if payload.max_open_chats is not None:
        agent.max_open_chats = payload.max_open_chats

    if payload.inbox_ids is not None:
        await db.execute(delete(AgentInboxAccess).where(AgentInboxAccess.user_id == agent.id))
        if not agent.all_inboxes:
            for iid in set(payload.inbox_ids):
                db.add(AgentInboxAccess(user_id=agent.id, inbox_id=iid))

    await db.commit()
    await db.refresh(agent)
    return await _user_to_out(db, agent)


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(
    agent_id: uuid.UUID, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    agent = await db.get(User, agent_id)
    if not agent or agent.role != "agent":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
    await db.delete(agent)
    await db.commit()
