"""Воронка для команды (SPEC 5.9 P1): время на шагах пути клиента и блок, на котором бросают
анкету. Чистые функции над событиями и ответами, без базы."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.domain.brief.config import load_config, question_map
from app.domain.brief.state import is_answered, visible_questions

# шаг: событие входа и событие выхода (серверные события, SPEC раздел 10)
STEP_EVENTS: list[tuple[str, str, str]] = [
    ("План", "project_created", "plan_confirmed"),
    ("Анкета", "plan_confirmed", "brief_completed"),
    ("ТЗ", "brief_completed", "tz_confirmed"),
    ("Концепция", "tz_confirmed", "concept_selected"),
    ("Итог", "concept_selected", "order_created"),
]


@dataclass(frozen=True)
class Ev:
    project_id: str
    name: str
    ts: datetime


@dataclass(frozen=True)
class StepStat:
    title: str
    started: int  # проектов вошло в шаг
    done: int  # из них вышло
    median_s: int | None
    p90_s: int | None


@dataclass(frozen=True)
class BlockExit:
    block_id: str
    title: str
    count: int


def _quantile(xs: list[float], q: float) -> int | None:
    """Квантиль с линейной интерполяцией между соседними значениями."""
    if not xs:
        return None
    s = sorted(xs)
    pos = q * (len(s) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return round(s[lo] + (s[hi] - s[lo]) * (pos - lo))


def step_times(events: list[Ev]) -> list[StepStat]:
    """По проекту: первое событие входа и первое событие выхода не раньше него. Повторы (план
    переподтверждён) время не меняют, выход раньше входа шаг не закрывает."""
    by: dict[str, dict[str, list[datetime]]] = defaultdict(lambda: defaultdict(list))
    for e in events:
        by[e.project_id][e.name].append(e.ts)
    out = []
    for title, start, end in STEP_EVENTS:
        started, spans = 0, []
        for evs in by.values():
            if not evs.get(start):
                continue
            t0 = min(evs[start])
            started += 1
            after = [t for t in evs.get(end, []) if t >= t0]
            if after:
                spans.append((min(after) - t0).total_seconds())
        out.append(
            StepStat(title, started, len(spans), _quantile(spans, 0.5), _quantile(spans, 0.9))
        )
    return out


def exit_block(answers: dict[str, Any], plan: dict[str, Any]) -> str:
    """Блок первого видимого вопроса без ответа; анкета без ответов выходит на первом."""
    qm = question_map()
    blocks = {q["id"]: b["id"] for b in load_config()["blocks"] for q in b["questions"]}
    for qid in visible_questions(answers, plan):
        if not is_answered(qm[qid], answers.get(qid)):
            return blocks[qid]
    return load_config()["blocks"][-1]["id"]  # всё отвечено, но «Готово» не нажато


def brief_exit(rows: list[tuple[dict[str, Any], dict[str, Any]]]) -> list[BlockExit]:
    """rows: (ответы, переменные плана) незаконченных анкет. Все блоки, включая нулевые."""
    counts: dict[str, int] = defaultdict(int)
    for answers, plan in rows:
        counts[exit_block(answers, plan)] += 1
    return [BlockExit(b["id"], b["title"], counts[b["id"]]) for b in load_config()["blocks"]]
