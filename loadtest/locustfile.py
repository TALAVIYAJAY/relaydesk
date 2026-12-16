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
            ws_host = self.host.replace("http://", "ws://").replace("https://", "wss://")
            self.ws = websocket.create_connection(f"{ws_host}/ws/visitor?token={self.token}", timeout=10)
            self.ws.send(json.dumps({"type": "sync", "after_seq": 0}))

    @task
    def send_chat_message(self):
        if not self.ws:
            return
        start = time.perf_counter()
        try:
            self.ws.send(
                json.dumps(
                    {
                        "type": "message.send",
                        "body": f"Load test message {uuid.uuid4().hex[:8]}",
                        "client_msg_id": uuid.uuid4().hex,
                    }
                )
            )
            self.ws.recv()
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

    def on_stop(self):
        if self.ws:
            try:
                self.ws.close()
            except Exception:
                pass
