"""Лимиты на вход: 10 попыток в минуту с IP, блокировка email после 5 неудач подряд.

Бэкенд Redis в проде (несколько процессов), память в тестах и при локальном запуске без Redis.
"""

import time
from typing import Protocol


class Backend(Protocol):
    def incr(self, key: str, ttl: int) -> int: ...
    def get(self, key: str) -> int: ...
    def delete(self, key: str) -> None: ...


class MemoryBackend:
    def __init__(self) -> None:
        self._data: dict[str, tuple[int, float]] = {}

    def incr(self, key: str, ttl: int) -> int:
        now = time.monotonic()
        value, exp = self._data.get(key, (0, now + ttl))
        if exp <= now:
            value, exp = 0, now + ttl
        value += 1
        self._data[key] = (value, exp)
        return value

    def get(self, key: str) -> int:
        value, exp = self._data.get(key, (0, 0.0))
        return value if exp > time.monotonic() else 0

    def delete(self, key: str) -> None:
        self._data.pop(key, None)

    def clear(self) -> None:
        self._data.clear()


class RedisBackend:
    def __init__(self, url: str) -> None:
        import redis

        self._r = redis.Redis.from_url(url)

    def incr(self, key: str, ttl: int) -> int:
        pipe = self._r.pipeline()
        pipe.incr(key)
        pipe.expire(key, ttl, nx=True)
        value, _ = pipe.execute()
        return int(value)

    def get(self, key: str) -> int:
        v = self._r.get(key)
        return int(v) if v else 0

    def delete(self, key: str) -> None:
        self._r.delete(key)


class LoginLimiter:
    def __init__(self, backend: Backend, ip_per_minute: int, email_max: int, lock_s: int):
        self.b = backend
        self.ip_per_minute = ip_per_minute
        self.email_max = email_max
        self.lock_s = lock_s

    def ip_allowed(self, ip: str) -> bool:
        return self.b.incr(f"login:ip:{ip}", 60) <= self.ip_per_minute

    def email_locked(self, email: str) -> bool:
        return self.b.get(f"login:fail:{email}") >= self.email_max

    def register_failure(self, email: str) -> None:
        self.b.incr(f"login:fail:{email}", self.lock_s)

    def reset(self, email: str) -> None:
        self.b.delete(f"login:fail:{email}")
