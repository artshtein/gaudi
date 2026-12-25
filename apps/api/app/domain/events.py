"""Разрешённые события воронки (SPEC раздел 10). Неизвестное имя отклоняется."""

ALLOWED_EVENTS = frozenset(
    {
        "signup",
        "project_created",
        "plan_method_selected",
        "plan_uploaded",
        "recognition_done",
        "plan_edit_action",
        "plan_confirmed",
        "brief_block_started",
        "brief_block_done",
        "brief_abandoned",
        "conflict_shown",
        "conflict_resolved",
        "tz_confirmed",
        "concepts_shown",
        "concept_selected",
        "order_created",
    }
)

# события, которые пишет только сервер
# шаги воронки строятся на них (app/domain/funnel.py): клиент не должен их подделывать
SERVER_ONLY_EVENTS = frozenset(
    {
        "recognition_done",
        "signup",
        "project_created",
        "plan_confirmed",
        "brief_completed",
        "tz_confirmed",
        "concept_selected",
        "order_created",
    }
)

MAX_PROPS_BYTES = 2048
