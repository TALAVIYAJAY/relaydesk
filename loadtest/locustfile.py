import json
import os
import time
import uuid

from locust import HttpUser, between, task
import websocket


WIDGET_KEY = os.getenv("LOAD_WIDGET_KEY", "")
ORIGIN = os.getenv("LOAD_ORIGIN", "http://localhost:8080")


class VisitorWSUser(HttpUser):
    wait_time = between(1.0, 3.0)

    def _connect_ws(self):
        ws_host = self.host.replace("http://", "ws://").replace("https://", "wss://")
        self.ws = websocket.create_connection(f"{ws_host}/ws/visitor?token={self.token}", timeout=15)
        self.ws.send(json.dumps({"type": "sync", "after_seq": 0}))
        self.ws.recv()

    def on_start(self):
        self.token = None
        self.ws = None
        if not WIDGET_KEY:
            return
        res = self.client.post(
            "/api/widget/session",
            headers={"Origin": ORIGIN},
            json={"widget_key": WIDGET_KEY, "answers": {}},
        )
        if res.status_code == 201:
            self.token = res.json()["visitor_token"]
            try:
                self._connect_ws()
            except Exception:
                self.ws = None

    @task
    def send_chat_message(self):
        if not self.token:
            return
        if not self.ws:
            try:
                self._connect_ws()
            except Exception:
                return
        start = time.perf_counter()
        cid = uuid.uuid4().hex
        try:
            self.ws.send(
                json.dumps(
                    {
                        "type": "message.send",
                        "body": f"Load test message {cid[:8]}",
                        "client_msg_id": cid,
                    }
                )
            )
            # Drain queued broadcast frames (message.new) up to 5 frames until our message.ack arrives
            for _ in range(5):
                raw = self.ws.recv()
                frame = json.loads(raw)
                if frame.get("type") == "message.ack" and frame.get("client_msg_id") == cid:
                    break
            elapsed = (time.perf_counter() - start) * 1000
            self.environment.events.request.fire(
                request_type="WS",
                name="ws_message_ack",
                response_time=elapsed,
                response_length=0,
                exception=None,
            )
        except Exception as exc:
            elapsed = (time.perf_counter() - start) * 1000
            self.environment.events.request.fire(
                request_type="WS",
                name="ws_message_ack",
                response_time=elapsed,
                response_length=0,
                exception=exc,
            )
            try:
                self.ws.close()
            except Exception:
                pass
            self.ws = None

    def on_stop(self):
        if self.ws:
            try:
                self.ws.close()
            except Exception:
                pass
