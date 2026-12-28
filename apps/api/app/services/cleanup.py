"""Уборка хранилища: файлы проектов, удалённых клиентом больше 30 дней назад (erase_deleted), и
исходники референсов, которые браузер загрузил, но не подтвердил (remove_stale_raw).

Подтверждённый исходник удаляет commit (routers/brief_photos.py). Если вкладку закрыли между
загрузкой и commit, файл с EXIF и геометкой остаётся в refs/<проект>/raw/. Правило хранилища
(lifecycle) здесь не годится: маску посреди пути S3 не умеет, а локальный диск правил не знает.
"""

import logging
import re
import time
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from app.core import storage
from app.db.base import session_scope
from app.db.models import Order, PlanSource, Project, User, ZhkTemplate

log = logging.getLogger(__name__)
RAW_MAX_AGE_S = 24 * 3600
ERASE_AFTER = timedelta(days=30)  # SPEC 5.2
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


OWN = re.compile(r"(?:plans|refs)/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})/.+")


def erase_deleted() -> int:
    """Стирает план и референсы проектов, которые клиент удалил больше 30 дней назад, и возвращает
    число файлов. Восстановить их нельзя, поэтому условия узкие: владелец клиент (черновики
    шаблонов это архивные проекты сотрудников, D-058), заказа не было ни в каком статусе.
    Записи в базе остаются, у источников плана убираются ссылки на файлы."""
    found: dict[uuid.UUID, list[str]] = {}
    for root in ("plans/", "refs/"):
        for key, _ in storage.list_files(root):
            if m := OWN.fullmatch(key):
                found.setdefault(uuid.UUID(m[1]), []).append(key)
    if not found:
        return 0
    with session_scope() as db:
        workspaces = select(ZhkTemplate.workspace_project_id).where(
            ZhkTemplate.workspace_project_id.is_not(None)
        )
        gone = set(
            db.scalars(
                select(Project.id)
                .join(User, User.id == Project.user_id)
                .where(
                    Project.archived_at < datetime.now(UTC) - ERASE_AFTER,
                    User.role == "client",
                    Project.id.not_in(select(Order.project_id)),
                    Project.id.not_in(workspaces),
                )
            )
        )
    count = 0
    for pid in sorted(gone & found.keys()):
        for key in found[pid]:
            storage.delete(key)
            count += 1
        # после файлов: если удаление оборвётся, завтра продолжим по списку хранилища
        with session_scope() as db:
            db.execute(
                update(PlanSource)
                .where(PlanSource.project_id == pid)
                .values(file_key=None, underlay_key=None, page_keys=[])
            )
            db.commit()
    log.info("cleanup: стёрто файлов удалённых проектов: %d", count)
    return count
