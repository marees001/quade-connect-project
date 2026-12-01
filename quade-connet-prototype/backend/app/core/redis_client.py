import time
import json
from typing import Optional, Dict, Any
from app.core.config import settings

# Memory fallback storage if Redis service is temporarily disconnected locally
_MEMORY_CACHE: Dict[str, Dict[str, Any]] = {}

class RedisManager:
    def __init__(self):
        self._client = None
        self._is_redis_available = False
        self._init_redis()

    def _init_redis(self):
        import os
        import socket
        if os.getenv("DISABLE_REDIS", "").lower() in ("1", "true", "yes"):
            self._is_redis_available = False
            return
        try:
            with socket.create_connection((settings.REDIS_HOST, int(settings.REDIS_PORT)), timeout=0.2):
                pass
            import redis
            self._client = redis.Redis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                decode_responses=True,
                socket_connect_timeout=0.5,
                socket_timeout=0.5,
            )
            self._client.ping()
            self._is_redis_available = True
        except Exception:
            self._is_redis_available = False

    def set_otp(self, key: str, data: dict, expiry_seconds: int = 300) -> bool:
        """Stores pending registration data with TTL (default 5 minutes)"""
        if self._is_redis_available and self._client:
            try:
                self._client.setex(key, expiry_seconds, json.dumps(data))
                return True
            except Exception:
                self._is_redis_available = False

        # Fallback to in-memory TTL storage
        _MEMORY_CACHE[key] = {
            "data": data,
            "expires_at": time.time() + expiry_seconds
        }
        return True

    def get_otp(self, key: str) -> Optional[dict]:
        """Retrieves and verifies TTL for pending registration data"""
        if self._is_redis_available and self._client:
            try:
                val = self._client.get(key)
                if val:
                    return json.loads(val)
                return None
            except Exception:
                self._is_redis_available = False

        # Fallback to in-memory TTL storage
        record = _MEMORY_CACHE.get(key)
        if not record:
            return None
        
        if time.time() > record["expires_at"]:
            del _MEMORY_CACHE[key]
            return None
            
        return record["data"]

    def delete_otp(self, key: str) -> None:
        if self._is_redis_available and self._client:
            try:
                self._client.delete(key)
            except Exception:
                pass
        if key in _MEMORY_CACHE:
            del _MEMORY_CACHE[key]

redis_client = RedisManager()

