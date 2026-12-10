"""RQ-воркер. Задачи распознавания появятся на этапе 6 (SPEC раздел 6)."""

import os

from redis import Redis
from rq import Queue, Worker

QUEUES = ["recognition", "default"]


def main() -> None:
    conn = Redis.from_url(os.environ.get("REDIS_URL", "redis://localhost:6379/0"))
    Worker([Queue(q, connection=conn) for q in QUEUES], connection=conn).work()


if __name__ == "__main__":
    main()
