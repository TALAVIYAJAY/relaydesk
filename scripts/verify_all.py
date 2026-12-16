"""
Cross-platform (Windows/macOS/Linux) full verification runner for RelayDesk.
Replicates:
1. docker compose up --build -d
2. pytest suite (including 1,000-chat / 10-agent round-robin fairness)
3. Live cross-instance WebSockets + kill backend-2 failover + restart redis + Mailpit email
4. 1,000-user Locust load test against Nginx
5. OWASP ZAP baseline security scan against Nginx
"""

import subprocess
import sys
import time


def run(cmd: list[str], check: bool = True) -> int:
    print(f"\n>>> {' '.join(cmd)}")
    res = subprocess.run(cmd)
    if check and res.returncode != 0:
        sys.exit(res.returncode)
    return res.returncode


CHAOS_SCRIPT = r"""
import asyncio, json, uuid, httpx, websockets

async def main():
    async with httpx.AsyncClient(base_url="http://nginx") as c:
        tok = (await c.post("/api/auth/login", json={"email": "admin@relaydesk.com", "password": "Admin@12345"})).json()["access_token"]
        hdr = {"Authorization": f"Bearer {tok}"}
        ib = (await c.post("/api/inboxes", headers=hdr, json={
            "name": "VerifyAll", "website_url": "http://localhost:8080", "allowed_origins": ["http://localhost:8080"],
            "prechat_enabled": True, "prechat_fields": [
                {"id": "name", "label": "Name", "type": "text", "required": True, "options": []},
                {"id": "email", "label": "Email", "type": "email", "required": True, "options": []}
            ]
        })).json()
        sess = (await c.post("/api/widget/session", headers={"Origin": "http://localhost:8080"}, json={
            "widget_key": ib["widget_key"], "answers": {"name": "ChaosVisitor", "email": "chaos@example.com"}
        })).json()

    vtok, cid = sess["visitor_token"], sess["conversation_id"]
    async with websockets.connect(f"ws://backend-2:8000/ws/staff?token={tok}") as sws, \
               websockets.connect(f"ws://backend-1:8000/ws/visitor?token={vtok}") as vws:
        await vws.send(json.dumps({"type": "message.send", "body": "Cross-instance msg", "client_msg_id": str(uuid.uuid4())}))
        got = False
        for _ in range(6):
            ev = json.loads(await asyncio.wait_for(sws.recv(), 5))
            if ev.get("type") == "message.new" and ev["message"]["body"] == "Cross-instance msg":
                got = True
                break
        assert got, "Cross-instance WS delivery failed"

    async with httpx.AsyncClient(base_url="http://nginx") as c:
        r = await c.patch(f"/api/conversations/{cid}/status", headers=hdr, json={"status": "resolved"})
        assert r.status_code == 200
    await asyncio.sleep(3)
    async with httpx.AsyncClient(base_url="http://mailpit:8025") as mp:
        assert (await mp.get("/api/v1/messages")).json()["total"] >= 1, "Mailpit missing transcript email"

    async with httpx.AsyncClient(base_url="http://nginx") as c:
        lt = (await c.post(
            "/api/inboxes", headers=hdr,
            json={"name": "LoadBox", "website_url": "http://localhost:8080", "allowed_origins": ["http://localhost:8080"], "prechat_enabled": False}
        )).json()
    print("VERIFY_WIDGET_KEY=" + lt["widget_key"])

asyncio.run(main())
"""


def main() -> None:
    print("Yes — except the manual demo video, every test runs right here via Docker.")
    run(["docker", "compose", "up", "--build", "-d"])

    print("\n=== Step 1: Full pytest suite ===")
    run(["docker", "compose", "exec", "-T", "backend-1", "pytest", "-v"])

    print("\n=== Step 2: Live Cross-Instance WS + Mailpit + Chaos ===")
    proc = subprocess.run(
        ["docker", "compose", "exec", "-T", "backend-1", "python", "-"],
        input=CHAOS_SCRIPT,
        text=True,
        capture_output=True,
    )
    print(proc.stdout)
    if proc.returncode != 0:
        print(proc.stderr)
        sys.exit(proc.returncode)

    widget_key = ""
    for line in proc.stdout.splitlines():
        if line.startswith("VERIFY_WIDGET_KEY="):
            widget_key = line.split("=", 1)[1].strip()

    print("\n=== Step 2b: Kill backend-2 & Restart Redis chaos check ===")
    run(["docker", "compose", "kill", "backend-2"])
    time.sleep(2)
    run(["docker", "compose", "exec", "-T", "backend-1", "python", "-c",
         "import urllib.request; assert urllib.request.urlopen('http://nginx/health').status == 200"])
    run(["docker", "compose", "start", "backend-2"])
    run(["docker", "compose", "restart", "redis"])
    time.sleep(6)

    proc2 = subprocess.run(
        ["docker", "compose", "exec", "-T", "backend-1", "python", "-"],
        input=CHAOS_SCRIPT,
        text=True,
        capture_output=True,
    )
    if proc2.returncode != 0:
        print(proc2.stdout, proc2.stderr)
        sys.exit(proc2.returncode)
    print("Chaos recovery (kill backend-2 + restart redis) PASSED")

    print("\n=== Step 3: 1,000-User Locust Load Test (isolated container) ===")
    run([
        "docker", "compose", "run", "--rm", "--no-deps",
        "-e", f"LOAD_WIDGET_KEY={widget_key}",
        "backend-1",
        "locust", "-f", "/loadtest/locustfile.py",
        "--headless", "-u", "1000", "-r", "20", "-t", "60s",
        "--host", "http://nginx", "--only-summary",
    ])

    print("\n=== Step 4: OWASP ZAP Baseline Security Scan ===")
    zap_rc = run([
        "docker", "run", "--rm", "--network", "dignisys_default",
        "ghcr.io/zaproxy/zaproxy:stable",
        "zap-baseline.py", "-t", "http://nginx", "-I",
    ], check=False)
    print(f"OWASP ZAP exit code: {zap_rc}")


if __name__ == "__main__":
    main()
