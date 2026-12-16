import asyncio
from sqlalchemy import select

from app.config import get_settings
from app.db import AsyncSessionLocal
from app.models import User
from app.security import hash_password

settings = get_settings()


async def seed_admin() -> None:
    async with AsyncSessionLocal() as db:
        existing = await db.execute(select(User).where(User.email == settings.admin_email))
        if existing.scalar_one_or_none() is None:
            admin = User(
                email=settings.admin_email,
                password_hash=hash_password(settings.admin_password),
                name=settings.admin_name,
                role="admin",
                is_active=True,
                all_inboxes=True,
                status="online",
                max_open_chats=20,
            )
            db.add(admin)
            await db.commit()


if __name__ == "__main__":
    asyncio.run(seed_admin())
