import uuid
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, EmailStr, Field


# --- Auth ---
class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    id: uuid.UUID
    email: EmailStr
    name: str
    role: Literal["admin", "agent"]
    is_active: bool
    all_inboxes: bool
    status: Literal["online", "busy", "offline"]
    max_open_chats: int
    inbox_ids: list[uuid.UUID] = []

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# --- Inboxes & Pre-Chat Form ---
class PreChatField(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=120)
    type: Literal["text", "email", "phone", "dropdown", "textarea"]
    required: bool = False
    options: list[str] = Field(default_factory=list)


class InboxCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    website_url: str = Field(min_length=1, max_length=500)
    allowed_origins: list[str] = Field(min_length=1)
    greeting_message: str = Field(default="Hi! How can we help?", min_length=1, max_length=500)
    theme_color: str = Field(default="#2563eb", max_length=20)
    auto_assign: bool = True
    is_enabled: bool = True
    prechat_enabled: bool = True
    prechat_fields: list[PreChatField] = Field(default_factory=list)


class InboxUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    website_url: str | None = Field(default=None, min_length=1, max_length=500)
    allowed_origins: list[str] | None = None
    greeting_message: str | None = Field(default=None, min_length=1, max_length=500)
    theme_color: str | None = Field(default=None, max_length=20)
    auto_assign: bool | None = None
    is_enabled: bool | None = None
    prechat_enabled: bool | None = None
    prechat_fields: list[PreChatField] | None = None


class InboxOut(BaseModel):
    id: uuid.UUID
    name: str
    website_url: str
    allowed_origins: list[str]
    greeting_message: str
    theme_color: str
    auto_assign: bool
    is_enabled: bool
    prechat_enabled: bool
    prechat_fields: list[PreChatField]
    widget_key: str
    snippet: str
    created_at: datetime


# --- Agents ---
class AgentCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=1, max_length=120)
    all_inboxes: bool = False
    inbox_ids: list[uuid.UUID] = Field(default_factory=list)
    max_open_chats: int = Field(default=5, ge=1, le=1000)


class AgentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    is_active: bool | None = None
    all_inboxes: bool | None = None
    inbox_ids: list[uuid.UUID] | None = None
    max_open_chats: int | None = Field(default=None, ge=1, le=1000)


class AgentStatusUpdate(BaseModel):
    status: Literal["online", "busy", "offline"]


# --- Widget / Visitor ---
class WidgetConfigOut(BaseModel):
    inbox_id: uuid.UUID
    name: str
    greeting_message: str
    theme_color: str
    is_enabled: bool
    prechat_enabled: bool
    prechat_fields: list[PreChatField]


class WidgetSessionCreate(BaseModel):
    widget_key: str = Field(min_length=8, max_length=64)
    answers: dict[str, str] = Field(default_factory=dict)


class WidgetSessionOut(BaseModel):
    visitor_token: str
    conversation_id: uuid.UUID
    inbox_id: uuid.UUID
    greeting_message: str


# --- Conversations & Messages ---
class MessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    client_msg_id: str | None = Field(default=None, max_length=64)


class MessageOut(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    seq: int
    sender_type: Literal["visitor", "staff", "system"]
    sender_id: uuid.UUID | None
    sender_name: str
    body: str
    client_msg_id: str | None
    event_type: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class ConversationOut(BaseModel):
    id: uuid.UUID
    inbox_id: uuid.UUID
    assigned_agent_id: uuid.UUID | None
    assigned_agent_name: str | None = None
    visitor_name: str | None
    visitor_email: str | None
    prechat_answers: dict
    status: Literal["open", "pending", "resolved"]
    last_seq: int
    unread_staff_count: int
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None


class TransferRequest(BaseModel):
    target_user_id: uuid.UUID
    note: str | None = Field(default=None, max_length=500)


class ConversationStatusUpdate(BaseModel):
    status: Literal["open", "pending", "resolved"]
