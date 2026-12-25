"""Уборка хранилища: исходники референсов, которые браузер загрузил, но не подтвердил.

Подтверждённый исходник удаляет commit (routers/brief_photos.py). Если вкладку закрыли между
загрузкой и commit, файл с EXIF и геометкой остаётся в refs/<проект>/raw/. Правило хранилища
(lifecycle) здесь не годится: маску посреди пути S3 не умеет, а локальный диск правил не знает.
"""

import logging
import re
import time
import uuid

from sqlalchemy import select

from app.core import storage
from app.db.base import session_scope
from app.db.models import Project

log = logging.getLogger(__name__)
RAW_MAX_AGE_S = 24 * 3600
ROOT = "refs/"
# .part это недописанный файл локального хранилища (routers/files.py)
RAW = re.compile(
    ROOT + r"([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})/raw/[0-9a-f]{32}(?:\.part)?"
)


def remove_stale_raw() -> int:
    """Удаляет исходники старше суток и возвращает их число. Проекты в архиве и те, которых
    нет в базе, не трогает."""
    border = time.time() - RAW_MAX_AGE_S
    stale: dict[uuid.UUID, list[str]] = {}
    for key, written in storage.list_files(ROOT):
        m = RAW.fullmatch(key)
        if m and written < border:
            stale.setdefault(uuid.UUID(m[1]), []).append(key)
    if not stale:
        return 0
    with session_scope() as db:
        live = set(db.scalars(select(Project.id).where(Project.archived_at.is_(None))))
    keys = [k for pid, found in stale.items() if pid in live for k in found]
    for key in keys:
        storage.delete(key)
    log.info("cleanup: удалено исходников референсов: %d", len(keys))
    return len(keys)
