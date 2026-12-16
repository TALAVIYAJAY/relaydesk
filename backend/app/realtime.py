import asyncio
import logging
from collections import defaultdict
from fastapi import WebSocket
import redis.asyncio as aioredis
from redis.exceptions import RedisError

from app.config import get_settings

logger = logging.getLogger("relaydesk.realtime")
settings = get_settings()


class PubSubHub:
    """
    Manages local WebSocket subscriptions and fans out events across 2+ backend
    instances using a single Redis pattern subscription (conv:* and staff:inbox:*).
    Automatically reconnects if Redis restarts.
    """

    def __init__(self) -> None:
        self._channels: dict[str, set[WebSocket]] = defaultdict(set)
        self._task: asyncio.Task | None = None
        self._stopping = False

    def start(self) -> None:
        if self._task is None:
            self._stopping = False
            self._task = asyncio.create_task(self._listener_loop())

    async def stop(self) -> None:
        self._stopping = True
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    def subscribe(self, channel: str, ws: WebSocket) -> None:
        self._channels[channel].add(ws)

    def unsubscribe(self, channel: str, ws: WebSocket) -> None:
        conns = self._channels.get(channel)
        if conns:
            conns.discard(ws)
            if not conns:
                self._channels.pop(channel, None)

    def unsubscribe_all(self, ws: WebSocket, channels: list[str]) -> None:
        for ch in channels:
            self.unsubscribe(ch, ws)

    async def _broadcast_local(self, channel: str, payload: str) -> None:
        conns = list(self._channels.get(channel, ()))
        if not conns:
            return

        async def _safe_send(sock: WebSocket) -> None:
            try:
                await sock.send_text(payload)
            except Exception:
                self.unsubscribe(channel, sock)

        await asyncio.gather(*(_safe_send(s) for s in conns), return_exceptions=True)

    async def _listener_loop(self) -> None:
        backoff = 0.5
        while not self._stopping:
            client: aioredis.Redis | None = None
            pubsub = None
            try:
                client = aioredis.from_url(settings.redis_url, encoding="utf-8", decode_responses=True)
                pubsub = client.pubsub()
                await pubsub.psubscribe("conv:*", "staff:inbox:*")
                backoff = 0.5
                logger.info("Redis PubSubHub connected and subscribed")

                async for msg in pubsub.listen():
                    if self._stopping:
                        break
                    if msg.get("type") == "pmessage":
                        ch = msg.get("channel")
                        data = msg.get("data")
                        if isinstance(ch, str) and isinstance(data, str):
                            await self._broadcast_local(ch, data)
            except asyncio.CancelledError:
                break
            except (RedisError, OSError, Exception) as exc:
                logger.warning("Redis PubSubHub disconnected (%s), reconnecting in %.1fs", exc, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 5.0)
            finally:
                if pubsub:
                    try:
                        await pubsub.aclose()
                    except Exception:
                        pass
                if client:
                    try:
                        await client.aclose()
                    except Exception:
                        pass


hub = PubSubHub()
