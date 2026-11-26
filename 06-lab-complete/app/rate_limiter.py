import hashlib
import time
import uuid

from fastapi import HTTPException

from app.config import settings
from app.redis_client import r

WINDOW = 60


def check_rate_limit(key: str) -> None:
    rkey = "ratelimit:" + hashlib.sha256(key.encode()).hexdigest()[:16]
    now = time.time()
    pipe = r.pipeline()
    pipe.zremrangebyscore(rkey, 0, now - WINDOW)
    pipe.zcard(rkey)
    _, count = pipe.execute()
    if count >= settings.rate_limit_per_minute:
        raise HTTPException(status_code=429, detail="Rate limit exceeded",
                            headers={"Retry-After": str(WINDOW)})
    pipe = r.pipeline()
    pipe.zadd(rkey, {f"{now}-{uuid.uuid4().hex}": now})
    pipe.expire(rkey, WINDOW)
    pipe.execute()