"""RQ-воркер: генерация проектов (docs/GENERATOR.md 7), распознавание планов (SPEC 6) и раз в
час уборка хранилища, раз в сутки файлы удалённых проектов (services/cleanup.py)."""

import logging
import os
import time

from redis import Redis
from redis.exceptions import RedisError
from rq import Queue, Worker

from app.core import logs

QUEUES = ["generation", "recognition", "default"]
# что и как часто; после перезапуска воркера обе задачи идут сразу, повтор безвреден
CLEANUP = {
    "app.services.cleanup.remove_stale_raw": 3600,
    "app.services.cleanup.erase_deleted": 24 * 3600,
}
log = logging.getLogger(__name__)


class GaudiWorker(Worker):
    """Воркер, который сам ставит уборку в очередь default. Обслуживание RQ запускает при старте
    и каждые 10 минут, поэтому отдельный планировщик в docker-compose не нужен."""

    _cleaned_at: dict[str, float] | None = None

    def run_maintenance_tasks(self) -> None:
        super().run_maintenance_tasks()
        now = time.monotonic()
        done = self._cleaned_at = self._cleaned_at or {}
        for task, every in CLEANUP.items():
            if task in done and now - done[task] < every:
                continue
            done[task] = now
            try:
                Queue("default", connection=self.connection).enqueue(
                    task, job_timeout=600, result_ttl=0
                )
            except RedisError:  # уборка подождёт, воркер важнее
                log.warning("cleanup: %s не поставлена в очередь", task, exc_info=True)


def main() -> None:
    logs.setup()
    conn = Redis.from_url(os.environ.get("REDIS_URL", "redis://localhost:6379/0"))
    GaudiWorker([Queue(q, connection=conn) for q in QUEUES], connection=conn).work()


if __name__ == "__main__":
    main()
