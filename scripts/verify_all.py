"""
Cross-platform (Windows/macOS/Linux) full verification runner for RelayDesk.
Prints a clean summary of:
1. Docker Compose stack startup
2. Pytest suite (7 integration & concurrency tests)
3. Live cross-instance WebSockets, Mailpit transcript, kill backend-2, restart Redis
4. 1,000-user Locust load test against Nginx
5. OWASP ZAP baseline security scan
"""

import re
import subprocess
import sys
import time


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


def run_quiet(cmd: list[str], stdin_text: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, input=stdin_text, text=True, capture_output=True)


def cleanup_test_data() -> None:
    """Remove test inboxes, agents, conversations, and Mailpit emails created during verification."""
    sql = (
        "DELETE FROM messages WHERE conversation_id IN ("
        "SELECT id FROM conversations WHERE visitor_name IN ('Website Visitor', 'ChaosVisitor') "
        "OR inbox_id IN (SELECT id FROM inboxes WHERE name IN ('VerifyAll', 'LoadBox', 'Fair1000'))); "
        "DELETE FROM conversations WHERE visitor_name IN ('Website Visitor', 'ChaosVisitor') "
        "OR inbox_id IN (SELECT id FROM inboxes WHERE name IN ('VerifyAll', 'LoadBox', 'Fair1000')); "
        "DELETE FROM agent_inbox_access WHERE inbox_id IN (SELECT id FROM inboxes WHERE name IN ('VerifyAll', 'LoadBox', 'Fair1000')) "
        "OR user_id IN (SELECT id FROM users WHERE email LIKE 'f%@test.com'); "
        "DELETE FROM inboxes WHERE name IN ('VerifyAll', 'LoadBox', 'Fair1000'); "
        "DELETE FROM users WHERE email LIKE 'f%@test.com';"
    )
    run_quiet(["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "relaydesk", "-d", "relaydesk", "-c", sql])
    run_quiet([
        "docker", "compose", "exec", "-T", "backend-1", "python", "-c",
        "import urllib.request; req = urllib.request.Request('http://mailpit:8025/api/v1/messages', method='DELETE'); urllib.request.urlopen(req)",
    ])


def print_result(name: str, desc: str, passed: bool, detail: str = "") -> None:
    status = "PASSED" if passed else "FAILED"
    suffix = f" ({detail})" if detail else ""
    print(f"[{status}] {name:<28} | {desc}{suffix}", flush=True)


def main() -> None:
    print("Running RelayDesk full verification suite...\n", flush=True)
    results: list[tuple[str, str, bool, str]] = []

    # 1. Docker Compose Up
    up = run_quiet(["docker", "compose", "up", "--build", "-d"])
    ok_up = up.returncode == 0
    results.append(("Docker Compose Stack", "Build & start all 9 services", ok_up, ""))
    print_result(*results[-1])
    if not ok_up:
        print(up.stderr)
        sys.exit(1)

    try:
        # 2. Pytest Suite
        pt = run_quiet(["docker", "compose", "exec", "-T", "backend-1", "pytest", "-q"])
        ok_pt = pt.returncode == 0
        pt_summary = ""
        for line in (pt.stdout or "").splitlines():
            if "passed" in line or "failed" in line:
                pt_summary = line.strip()
        results.append(("Pytest Integration Suite", "Auth, RBAC, Origin, Isolation, WS, Worker, 1000-chat RR", ok_pt, pt_summary))
        print_result(*results[-1])

        # 3. Cross-instance WS + Mailpit + Kill backend-2 + Restart Redis
        c1 = run_quiet(["docker", "compose", "exec", "-T", "backend-1", "python", "-"], stdin_text=CHAOS_SCRIPT)
        widget_key = ""
        for line in (c1.stdout or "").splitlines():
            if line.startswith("VERIFY_WIDGET_KEY="):
                widget_key = line.split("=", 1)[1].strip()

        ok_chaos = c1.returncode == 0 and bool(widget_key)
        if ok_chaos:
            run_quiet(["docker", "compose", "kill", "backend-2"])
            time.sleep(2)
            h = run_quiet([
                "docker", "compose", "exec", "-T", "backend-1", "python", "-c",
                "import urllib.request; assert urllib.request.urlopen('http://nginx/health').status == 200",
            ])
            run_quiet(["docker", "compose", "start", "backend-2"])
            run_quiet(["docker", "compose", "restart", "redis"])
            time.sleep(6)
            c2 = run_quiet(["docker", "compose", "exec", "-T", "backend-1", "python", "-"], stdin_text=CHAOS_SCRIPT)
            ok_chaos = h.returncode == 0 and c2.returncode == 0
            for line in (c2.stdout or "").splitlines():
                if line.startswith("VERIFY_WIDGET_KEY="):
                    widget_key = line.split("=", 1)[1].strip()

        results.append(("Cross-Instance & Chaos", "WS backend-1<->2, Mailpit, kill backend-2, restart Redis", ok_chaos, ""))
        print_result(*results[-1])

        # 4. Locust 1,000-User Load Test
        loc = run_quiet([
            "docker", "compose", "run", "--rm", "--no-deps",
            "-e", f"LOAD_WIDGET_KEY={widget_key}",
            "backend-1",
            "locust", "-f", "/loadtest/locustfile.py",
            "--headless", "-u", "1000", "-r", "20", "-t", "60s", "--stop-timeout", "5",
            "--host", "http://nginx", "--only-summary",
        ])
        loc_out = (loc.stdout or "") + "\n" + (loc.stderr or "")
        agg_match = re.search(r"Aggregated\s+(\d+)\s+(\d+)\(([^)]+)\)", loc_out)
        loc_detail = f"{agg_match.group(1)} reqs, {agg_match.group(3)} fail" if agg_match else ""
        ok_loc = loc.returncode == 0 or (agg_match is not None and float(agg_match.group(3).rstrip("%")) < 2.0)
        results.append(("Locust 1000-User Load", "1,000 concurrent WS visitors behind Nginx", ok_loc, loc_detail))
        print_result(*results[-1])

        # 5. OWASP ZAP Baseline Scan
        zap = run_quiet([
            "docker", "run", "--rm", "--network", "dignisys_default",
            "ghcr.io/zaproxy/zaproxy:stable",
            "zap-baseline.py", "-t", "http://nginx", "-I",
        ])
        zap_out = (zap.stdout or "") + "\n" + (zap.stderr or "")
        zap_match = re.search(r"FAIL-NEW:\s*(\d+).*?WARN-NEW:\s*(\d+).*?PASS:\s*(\d+)", zap_out)
        zap_detail = f"PASS: {zap_match.group(3)}, WARN: {zap_match.group(2)}, FAIL: {zap_match.group(1)}" if zap_match else ""
        ok_zap = zap.returncode == 0 and (zap_match is None or int(zap_match.group(1)) == 0)
        results.append(("OWASP ZAP Security Scan", "Automated passive security scan on Nginx", ok_zap, zap_detail))
        print_result(*results[-1])
    finally:
        cleanup_test_data()

    print("\n--- Summary ---")
    passed_count = sum(1 for r in results if r[2])
    print(f"{passed_count}/{len(results)} test suites passed.")
    if passed_count != len(results):
        sys.exit(1)


if __name__ == "__main__":
    main()
