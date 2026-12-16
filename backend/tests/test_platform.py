import asyncio
import uuid
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.config import get_settings
from app.db import AsyncSessionLocal, engine
from app.main import app
from app.redis_client import close_redis, get_redis
from app.seed import seed_admin
from app.worker import send_transcript_email

settings = get_settings()


@pytest_asyncio.fixture(autouse=True)
async def clean_db():
    await get_redis().flushdb()
    async with AsyncSessionLocal() as db:
        await db.execute(text("TRUNCATE messages, conversations, agent_inbox_access, inboxes, users CASCADE"))
        await db.commit()
    await seed_admin()
    await close_redis()
    await engine.dispose()
    yield
    await get_redis().flushdb()
    await close_redis()
    await engine.dispose()


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


async def _login(client: AsyncClient, email: str, password: str) -> str:
    res = await client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


@pytest.mark.asyncio
async def test_auth_rbac_and_origin_and_prechat(client: AsyncClient):
    admin_tok = await _login(client, settings.admin_email, settings.admin_password)
    admin_hdr = {"Authorization": f"Bearer {admin_tok}"}

    # Create inbox with strict origin + required prechat field
    ib_res = await client.post(
        "/api/inboxes",
        headers=admin_hdr,
        json={
            "name": "Shop",
            "website_url": "https://shop.example.com",
            "allowed_origins": ["https://shop.example.com"],
            "prechat_enabled": True,
            "prechat_fields": [
                {"id": "name", "label": "Name", "type": "text", "required": True, "options": []},
                {"id": "email", "label": "Email", "type": "email", "required": True, "options": []},
            ],
        },
    )
    assert ib_res.status_code == 201
    inbox = ib_res.json()

    # Non-allowed origin rejected
    bad_cfg = await client.get(
        f"/api/widget/config?widget_key={inbox['widget_key']}",
        headers={"Origin": "https://evil.example.com"},
    )
    assert bad_cfg.status_code == 403

    # Missing required prechat field rejected
    bad_sess = await client.post(
        "/api/widget/session",
        headers={"Origin": "https://shop.example.com"},
        json={"widget_key": inbox["widget_key"], "answers": {"name": "Alice"}},
    )
    assert bad_sess.status_code == 422

    # Valid session created
    ok_sess = await client.post(
        "/api/widget/session",
        headers={"Origin": "https://shop.example.com"},
        json={"widget_key": inbox["widget_key"], "answers": {"name": "Alice", "email": "alice@test.com"}},
    )
    assert ok_sess.status_code == 201

    # Disabled inbox blocks new chats
    await client.patch(f"/api/inboxes/{inbox['id']}", headers=admin_hdr, json={"is_enabled": False})
    disabled_sess = await client.post(
        "/api/widget/session",
        headers={"Origin": "https://shop.example.com"},
        json={"widget_key": inbox["widget_key"], "answers": {"name": "Bob", "email": "bob@test.com"}},
    )
    assert disabled_sess.status_code == 403

    # Re-enable inbox with prechat_enabled=False -> empty answers succeed without rebuild
    await client.patch(
        f"/api/inboxes/{inbox['id']}",
        headers=admin_hdr,
        json={"is_enabled": True, "prechat_enabled": False},
    )
    no_prechat_sess = await client.post(
        "/api/widget/session",
        headers={"Origin": "https://shop.example.com"},
        json={"widget_key": inbox["widget_key"], "answers": {}},
    )
    assert no_prechat_sess.status_code == 201


@pytest.mark.asyncio
async def test_inbox_access_visitor_isolation_and_transfer(client: AsyncClient):
    admin_tok = await _login(client, settings.admin_email, settings.admin_password)
    admin_hdr = {"Authorization": f"Bearer {admin_tok}"}

    ib_a = (
        await client.post(
            "/api/inboxes",
            headers=admin_hdr,
            json={"name": "A", "website_url": "http://a.test", "allowed_origins": ["http://a.test"], "prechat_enabled": False},
        )
    ).json()
    ib_b = (
        await client.post(
            "/api/inboxes",
            headers=admin_hdr,
            json={"name": "B", "website_url": "http://b.test", "allowed_origins": ["http://b.test"], "prechat_enabled": False},
        )
    ).json()

    ag_a = (
        await client.post(
            "/api/agents",
            headers=admin_hdr,
            json={"name": "Agent A", "email": "a@test.com", "password": "Password123", "all_inboxes": False, "inbox_ids": [ib_a["id"]]},
        )
    ).json()
    ag_b = (
        await client.post(
            "/api/agents",
            headers=admin_hdr,
            json={"name": "Agent B", "email": "b@test.com", "password": "Password123", "all_inboxes": False, "inbox_ids": [ib_b["id"]]},
        )
    ).json()

    tok_a = await _login(client, "a@test.com", "Password123")
    tok_b = await _login(client, "b@test.com", "Password123")

    # Agent cannot create inbox (admin only)
    assert (
        await client.post(
            "/api/inboxes",
            headers={"Authorization": f"Bearer {tok_a}"},
            json={"name": "X", "website_url": "http://x.test", "allowed_origins": ["http://x.test"]},
        )
    ).status_code == 403

    # Visitor 1 in Inbox A, Visitor 2 in Inbox B
    s1 = (await client.post("/api/widget/session", headers={"Origin": "http://a.test"}, json={"widget_key": ib_a["widget_key"], "answers": {}})).json()
    s2 = (await client.post("/api/widget/session", headers={"Origin": "http://b.test"}, json={"widget_key": ib_b["widget_key"], "answers": {}})).json()

    # Agent A cannot open conversation in Inbox B
    assert (await client.get(f"/api/conversations/{s2['conversation_id']}", headers={"Authorization": f"Bearer {tok_a}"})).status_code == 403

    # Transfer to agent without access to Inbox A is rejected
    bad_tr = await client.post(
        f"/api/conversations/{s1['conversation_id']}/transfer",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"target_user_id": ag_b["id"], "note": "Should fail"},
    )
    assert bad_tr.status_code == 400

    # Visitor 1 sends message with idempotency key; Visitor 2 cannot see it
    cid = str(uuid.uuid4())
    m1 = await client.post(
        "/api/widget/messages",
        headers={"X-Visitor-Token": s1["visitor_token"]},
        json={"body": "Hello from V1", "client_msg_id": cid},
    )
    assert m1.status_code == 201
    m1_dup = await client.post(
        "/api/widget/messages",
        headers={"X-Visitor-Token": s1["visitor_token"]},
        json={"body": "Hello from V1", "client_msg_id": cid},
    )
    assert m1_dup.json()["id"] == m1.json()["id"]

    v2_msgs = (await client.get("/api/widget/messages", headers={"X-Visitor-Token": s2["visitor_token"]})).json()
    assert len(v2_msgs) == 0

    # Agent with all_inboxes=True can access both Inbox A and Inbox B
    ag_all = (
        await client.post(
            "/api/agents",
            headers=admin_hdr,
            json={"name": "Agent All", "email": "all@test.com", "password": "Password123", "all_inboxes": True},
        )
    ).json()
    tok_all = await _login(client, "all@test.com", "Password123")
    assert (await client.get(f"/api/conversations/{s1['conversation_id']}", headers={"Authorization": f"Bearer {tok_all}"})).status_code == 200
    assert (await client.get(f"/api/conversations/{s2['conversation_id']}", headers={"Authorization": f"Bearer {tok_all}"})).status_code == 200

    # Valid transfer to Agent All with internal note + timeline event
    tr = await client.post(
        f"/api/conversations/{s1['conversation_id']}/transfer",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"target_user_id": ag_all["id"], "note": "Escalating"},
    )
    assert tr.status_code == 200
    assert tr.json()["assigned_agent_id"] == ag_all["id"]

    # Transfer to an Admin also succeeds
    admin_me = (await client.get("/api/auth/me", headers=admin_hdr)).json()
    tr_admin = await client.post(
        f"/api/conversations/{s1['conversation_id']}/transfer",
        headers={"Authorization": f"Bearer {tok_all}"},
        json={"target_user_id": admin_me["id"], "note": "To admin"},
    )
    assert tr_admin.status_code == 200
    assert tr_admin.json()["assigned_agent_id"] == admin_me["id"]

    # Admin can reply to conversation assigned to an agent
    admin_reply = await client.post(
        f"/api/conversations/{s1['conversation_id']}/messages",
        headers=admin_hdr,
        json={"body": "Admin stepping in", "client_msg_id": str(uuid.uuid4())},
    )
    assert admin_reply.status_code == 201

    # Staff timeline has system events, but visitor endpoint hides system events
    staff_msgs = (await client.get(f"/api/conversations/{s1['conversation_id']}", headers=admin_hdr)).json()["messages"]
    assert any(m["sender_type"] == "system" and m["event_type"] == "transferred" for m in staff_msgs)
    v1_msgs = (await client.get("/api/widget/messages", headers={"X-Visitor-Token": s1["visitor_token"]})).json()
    assert all(m["sender_type"] != "system" for m in v1_msgs)

    # Resolve and reopen
    res_conv = await client.patch(
        f"/api/conversations/{s1['conversation_id']}/status",
        headers=admin_hdr,
        json={"status": "resolved"},
    )
    assert res_conv.status_code == 200 and res_conv.json()["status"] == "resolved"
    reopen_conv = await client.patch(
        f"/api/conversations/{s1['conversation_id']}/status",
        headers=admin_hdr,
        json={"status": "open"},
    )
    assert reopen_conv.status_code == 200 and reopen_conv.json()["status"] == "open"


@pytest.mark.asyncio
async def test_brute_force_lockout_and_xss_payload(client: AsyncClient):
    admin_tok = await _login(client, settings.admin_email, settings.admin_password)
    admin_hdr = {"Authorization": f"Bearer {admin_tok}"}
    ib = (
        await client.post(
            "/api/inboxes",
            headers=admin_hdr,
            json={
                "name": "XSSBox",
                "website_url": "http://xss.test",
                "allowed_origins": ["http://xss.test"],
                "prechat_enabled": True,
                "prechat_fields": [{"id": "name", "label": "Name", "type": "text", "required": True, "options": []}],
            },
        )
    ).json()

    xss = "<script>alert(1)</script>"
    sess = (
        await client.post(
            "/api/widget/session",
            headers={"Origin": "http://xss.test"},
            json={"widget_key": ib["widget_key"], "answers": {"name": xss}},
        )
    ).json()
    msg = await client.post(
        "/api/widget/messages",
        headers={"X-Visitor-Token": sess["visitor_token"]},
        json={"body": xss, "client_msg_id": str(uuid.uuid4())},
    )
    assert msg.status_code == 201
    assert msg.json()["body"] == xss

    # 5 failed logins trigger 429 lockout
    for _ in range(5):
        r = await client.post("/api/auth/login", json={"email": settings.admin_email, "password": "wrong"})
        assert r.status_code == 401
    locked = await client.post("/api/auth/login", json={"email": settings.admin_email, "password": settings.admin_password})
    assert locked.status_code == 429


@pytest.mark.asyncio
async def test_visitor_rate_limit_and_transcript_idempotency(client: AsyncClient):
    admin_tok = await _login(client, settings.admin_email, settings.admin_password)
    admin_hdr = {"Authorization": f"Bearer {admin_tok}"}
    ib = (
        await client.post(
            "/api/inboxes",
            headers=admin_hdr,
            json={
                "name": "RateBox",
                "website_url": "http://rate.test",
                "allowed_origins": ["http://rate.test"],
                "prechat_enabled": True,
                "prechat_fields": [{"id": "email", "label": "Email", "type": "email", "required": True, "options": []}],
            },
        )
    ).json()
    sess = (
        await client.post(
            "/api/widget/session",
            headers={"Origin": "http://rate.test"},
            json={"widget_key": ib["widget_key"], "answers": {"email": "visitor@example.com"}},
        )
    ).json()

    # 60 messages allowed, 61st throttled with 429
    for i in range(60):
        r = await client.post(
            "/api/widget/messages",
            headers={"X-Visitor-Token": sess["visitor_token"]},
            json={"body": f"msg {i}", "client_msg_id": str(uuid.uuid4())},
        )
        assert r.status_code == 201
    throttled = await client.post(
        "/api/widget/messages",
        headers={"X-Visitor-Token": sess["visitor_token"]},
        json={"body": "flood", "client_msg_id": str(uuid.uuid4())},
    )
    assert throttled.status_code == 429

    # Transcript worker sends once and is idempotent on retry
    with patch("app.worker.aiosmtplib.send", new_callable=AsyncMock) as mock_send:
        res1 = await send_transcript_email({}, sess["conversation_id"])
        res2 = await send_transcript_email({}, sess["conversation_id"])
        assert res1 == "sent"
        assert res2 == "already_sent"
        assert mock_send.await_count == 1


def test_websocket_auth_inbox_check_and_reconnect_sync():
    with TestClient(app) as tc:
        tok = tc.post("/api/auth/login", json={"email": settings.admin_email, "password": settings.admin_password}).json()["access_token"]
        hdr = {"Authorization": f"Bearer {tok}"}

        ib_a = tc.post(
            "/api/inboxes",
            headers=hdr,
            json={"name": "WSA", "website_url": "http://wsa.test", "allowed_origins": ["http://wsa.test"], "prechat_enabled": False},
        ).json()
        ib_b = tc.post(
            "/api/inboxes",
            headers=hdr,
            json={"name": "WSB", "website_url": "http://wsb.test", "allowed_origins": ["http://wsb.test"], "prechat_enabled": False},
        ).json()
        tc.post(
            "/api/agents",
            headers=hdr,
            json={"name": "WSAgA", "email": "wsaga@test.com", "password": "Password123", "all_inboxes": False, "inbox_ids": [ib_a["id"]]},
        )
        tok_a = tc.post("/api/auth/login", json={"email": "wsaga@test.com", "password": "Password123"}).json()["access_token"]

        s_b = tc.post("/api/widget/session", headers={"Origin": "http://wsb.test"}, json={"widget_key": ib_b["widget_key"], "answers": {}}).json()

        # Staff WS rejects Agent A trying to send to Inbox B
        with tc.websocket_connect(f"/ws/staff?token={tok_a}") as sws:
            sws.send_json({"type": "message.send", "conversation_id": s_b["conversation_id"], "body": "Hack", "client_msg_id": "1"})
            err = sws.receive_json()
            assert err["type"] == "error" and err["detail"] == "Forbidden"

        # Visitor WS persists message and sync(after_seq=0) replays it on reconnect
        with tc.websocket_connect(f"/ws/visitor?token={s_b['visitor_token']}") as vws:
            vws.send_json({"type": "message.send", "body": "Before drop", "client_msg_id": "c1"})
            ack = vws.receive_json()
            assert ack["type"] == "message.ack"

        with tc.websocket_connect(f"/ws/visitor?token={s_b['visitor_token']}") as vws2:
            vws2.send_json({"type": "sync", "after_seq": 0})
            synced = vws2.receive_json()
            assert synced["type"] == "sync.messages"
            assert any(m["body"] == "Before drop" for m in synced["messages"])


@pytest.mark.asyncio
async def test_round_robin_fairness_and_offline_queue(client: AsyncClient):
    admin_tok = await _login(client, settings.admin_email, settings.admin_password)
    admin_hdr = {"Authorization": f"Bearer {admin_tok}"}

    ib = (
        await client.post(
            "/api/inboxes",
            headers=admin_hdr,
            json={"name": "Main", "website_url": "http://m.test", "allowed_origins": ["http://m.test"], "prechat_enabled": False},
        )
    ).json()

    # Create 3 agents (initially offline)
    agent_tokens = []
    for i in range(3):
        await client.post(
            "/api/agents",
            headers=admin_hdr,
            json={"name": f"Ag{i}", "email": f"ag{i}@test.com", "password": "Password123", "all_inboxes": True, "max_open_chats": 20},
        )
        agent_tokens.append(await _login(client, f"ag{i}@test.com", "Password123"))

    # Chat created while all agents offline stays unassigned
    queued = (await client.post("/api/widget/session", headers={"Origin": "http://m.test"}, json={"widget_key": ib["widget_key"], "answers": {}})).json()
    q_conv = (await client.get(f"/api/conversations/{queued['conversation_id']}", headers=admin_hdr)).json()["conversation"]
    assert q_conv["assigned_agent_id"] is None

    # Bring all 3 agents online -> queued chat gets assigned
    for tok in agent_tokens:
        await client.patch("/api/agents/me/status", headers={"Authorization": f"Bearer {tok}"}, json={"status": "online"})

    q_conv_after = (await client.get(f"/api/conversations/{queued['conversation_id']}", headers=admin_hdr)).json()["conversation"]
    assert q_conv_after["assigned_agent_id"] is not None

    # Create 30 more chats concurrently in batches -> exact 10/10/10 or balanced distribution
    async def create_one():
        r = await client.post("/api/widget/session", headers={"Origin": "http://m.test"}, json={"widget_key": ib["widget_key"], "answers": {}})
        assert r.status_code == 201

    await asyncio.gather(*[create_one() for _ in range(30)])
    all_convs = (await client.get("/api/conversations?limit=100", headers=admin_hdr)).json()
    counts: dict[str, int] = {}
    for c in all_convs:
        aid = c["assigned_agent_id"]
        assert aid is not None
        counts[aid] = counts.get(aid, 0) + 1
    assert len(counts) == 3
    assert max(counts.values()) - min(counts.values()) <= 1


@pytest.mark.asyncio
async def test_1000_conversations_10_agents_round_robin_fairness(client: AsyncClient):
    admin_tok = await _login(client, settings.admin_email, settings.admin_password)
    admin_hdr = {"Authorization": f"Bearer {admin_tok}"}

    ib = (
        await client.post(
            "/api/inboxes",
            headers=admin_hdr,
            json={"name": "Fair1000", "website_url": "http://f.test", "allowed_origins": ["http://f.test"], "prechat_enabled": False},
        )
    ).json()

    for i in range(10):
        ag_res = await client.post(
            "/api/agents",
            headers=admin_hdr,
            json={"name": f"F{i}", "email": f"f{i}@test.com", "password": "Password123", "all_inboxes": True, "max_open_chats": 200},
        )
        assert ag_res.status_code == 201, ag_res.text
        tok = await _login(client, f"f{i}@test.com", "Password123")
        await client.patch("/api/agents/me/status", headers={"Authorization": f"Bearer {tok}"}, json={"status": "online"})

    async def create_one():
        r = await client.post("/api/widget/session", headers={"Origin": "http://f.test"}, json={"widget_key": ib["widget_key"], "answers": {}})
        assert r.status_code == 201

    # 1,000 concurrent conversations in batches of 50
    for _ in range(20):
        await asyncio.gather(*[create_one() for _ in range(50)])

    counts: dict[str, int] = {}
    for offset in range(0, 1000, 200):
        page = (await client.get(f"/api/conversations?limit=200&offset={offset}", headers=admin_hdr)).json()
        for c in page:
            aid = c["assigned_agent_id"]
            assert aid is not None
            counts[aid] = counts.get(aid, 0) + 1

    assert len(counts) == 10
    for aid, cnt in counts.items():
        assert 98 <= cnt <= 102, f"Agent {aid} got {cnt} (expected 100 +/- 2)"
