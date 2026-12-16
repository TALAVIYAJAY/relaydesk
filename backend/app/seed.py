import asyncio
from sqlalchemy import select

from app.config import get_settings
from app.db import AsyncSessionLocal
from app.models import Inbox, User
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

        existing_inbox = await db.execute(select(Inbox).limit(1))
        if existing_inbox.scalar_one_or_none() is None:
            demo_inbox = Inbox(
                name="Acme Support",
                website_url="http://localhost:8080",
                allowed_origins=["http://localhost:8080", "http://localhost"],
                greeting_message="Hi! Welcome to Acme Support. How can we help today?",
                theme_color="#2563eb",
                auto_assign=True,
                is_enabled=True,
                prechat_enabled=True,
                prechat_fields=[
                    {"id": "name", "label": "Name", "type": "text", "required": True, "options": []},
                    {"id": "email", "label": "Email", "type": "email", "required": True, "options": []},
                ],
                widget_key="demo-acme-support-key",
            )
            db.add(demo_inbox)

        await db.commit()


if __name__ == "__main__":
    asyncio.run(seed_admin())
