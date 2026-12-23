"""Redis connection and the worker's wake-up signal.

The signal carries no data. Jobs live in PostgreSQL, so a lost signal only
delays a job until the worker's next poll.
"""

from __future__ import annotations

import logging
from functools import lru_cache

import redis
from redis.exceptions import RedisError

from .config import get_settings

SIGNAL = "ds:jobs:signal"
log = logging.getLogger("datasentinel.queue")


@lru_cache
def get_redis() -> redis.Redis:
    return redis.Redis.from_url(get_settings().redis_url, socket_timeout=5, socket_connect_timeout=2)


def wake_worker() -> None:
    try:
        client = get_redis()
        client.lpush(SIGNAL, "1")
        client.ltrim(SIGNAL, 0, 999)
    except RedisError:
        log.warning("redis unavailable; the worker will find the job when it polls")


def wait_for_signal(seconds: int) -> None:
    import time

    try:
        get_redis().brpop([SIGNAL], timeout=seconds)
    except RedisError:
        time.sleep(seconds)
