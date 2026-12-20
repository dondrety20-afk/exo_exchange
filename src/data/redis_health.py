"""Optional Redis health probe for the full Docker stack."""

from typing import Any

import redis


def check_redis(redis_url: str) -> dict[str, Any]:
    if not redis_url.strip():
        return {"configured": False, "status": "disabled"}
    client = redis.Redis.from_url(redis_url, socket_connect_timeout=2, socket_timeout=2)
    try:
        pong = client.ping()
        return {"configured": True, "status": "ok" if pong else "unavailable"}
    except redis.RedisError as exc:
        return {"configured": True, "status": "unavailable", "error": str(exc)}
    finally:
        client.close()
