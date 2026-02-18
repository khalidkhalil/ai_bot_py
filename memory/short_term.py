import json

import redis.asyncio as redis

from config import Settings
import structlog

logger = structlog.get_logger()


class ShortTermMemory:
    """
    Redis-based short-term session memory.
    Stores last N messages per session with TTL expiration.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.client: redis.Redis | None = None
        self.max_messages = settings.SHORT_TERM_MEMORY_SIZE
        self.ttl = settings.SHORT_TERM_MEMORY_TTL

    async def connect(self):
        """Connect to Redis."""
        self.client = redis.from_url(
            self.settings.REDIS_URL,
            db=self.settings.REDIS_AI_DB,
            decode_responses=True,
        )
        await self.client.ping()
        logger.info("Redis connected for short-term memory", db=self.settings.REDIS_AI_DB)

    async def disconnect(self):
        """Disconnect from Redis."""
        if self.client:
            await self.client.aclose()
            logger.info("Redis disconnected")

    def _key(self, session_id: str) -> str:
        """Generate Redis key for a session."""
        return f"ai:session:{session_id}"

    async def add_message(self, session_id: str, role: str, content: str):
        """Add a message to the session history."""
        key = self._key(session_id)
        message = json.dumps({"role": role, "content": content})
        await self.client.rpush(key, message)
        # Keep only last N messages
        await self.client.ltrim(key, -self.max_messages, -1)
        # Reset TTL
        await self.client.expire(key, self.ttl)

    async def get_history(self, session_id: str) -> list[dict]:
        """Get all messages in a session."""
        key = self._key(session_id)
        messages = await self.client.lrange(key, 0, -1)
        return [json.loads(m) for m in messages]

    async def clear(self, session_id: str):
        """Clear all messages in a session."""
        await self.client.delete(self._key(session_id))
