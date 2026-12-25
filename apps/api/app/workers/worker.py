"""RQ-воркер: генерация проектов (docs/GENERATOR.md 7), распознавание планов (SPEC 6) и раз в
час уборка хранилища (services/cleanup.py)."""

import logging
import os
import time

from redis import Redis
from redis.exceptions import RedisError
from rq import Queue, Worker

QUEUES = ["generation", "recognition", "default"]
CLEANUP_EVERY_S = 3600
log = logging.getLogger(__name__)


class GaudiWorker(Worker):
    """Воркер, который сам ставит уборку в очередь default. Обслуживание RQ запускает при старте
    и каждые 10 минут, поэтому отдельный планировщик в docker-compose не нужен."""

    _cleaned_at: float | None = None

    def run_maintenance_tasks(self) -> None:
        super().run_maintenance_tasks()
        now = time.monotonic()
        if self._cleaned_at is not None and now - self._cleaned_at < CLEANUP_EVERY_S:
            return
        self._cleaned_at = now
        try:
            Queue("default", connection=self.connection).enqueue(
                "app.services.cleanup.remove_stale_raw", job_timeout=600, result_ttl=0
            )
        except RedisError:  # уборка подождёт, воркер важнее
            log.warning("cleanup: не поставлена в очередь", exc_info=True)


def main() -> None:
    conn = Redis.from_url(os.environ.get("REDIS_URL", "redis://localhost:6379/0"))
    GaudiWorker([Queue(q, connection=conn) for q in QUEUES], connection=conn).work()


if __name__ == "__main__":
    main()
