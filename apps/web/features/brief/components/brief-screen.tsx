"use client"

import { ArrowLeft, ArrowRight } from "lucide-react"
import { useRouter, useSearchParams } from "next/navigation"
import { useEffect, useMemo, useRef, useState } from "react"
import { toast } from "sonner"

import { StepNavigation } from "@/components/step-navigation"
import step from "@/components/project-step.module.css"
import { track } from "@/features/projects/model/hooks"
import { ApiError, errorMessage } from "@/lib/http"

import { context, isAnswered, resolve } from "../logic"
import { useAnswers, useCompleteBrief } from "../model/hooks"
import { uploadsSettled } from "../model/photos"
import type { Answers, BriefConfig, PlanVars } from "../types"
import s from "./brief.module.css"
import { QuestionView } from "./question"

const SUMMARY = "summary"
const AFTER = "b4_spaces"

const plural = (n: number, one: string, few: string, many: string) => {
  const m10 = n % 10
  const m100 = n % 100
  return m10 === 1 && m100 !== 11
    ? one
    : m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)
      ? few
      : many
}

export function BriefScreen({
  projectId,
  cfg,
  initial,
  plan,
}: {
  projectId: string
  cfg: BriefConfig
  initial: Answers
  plan: PlanVars
}) {
  const router = useRouter()
  const search = useSearchParams()
  const { answers, set, flush, status, rejected, refusedNow } = useAnswers(projectId, initial)
  const complete = useCompleteBrief(projectId)
  const [showErrors, setShowErrors] = useState(false)
  const [finishing, setFinishing] = useState(false)
  const waiting = finishing || complete.isPending

  const { visible, effective } = useMemo(() => resolve(cfg, answers, plan), [cfg, answers, plan])
  const ctx = useMemo(() => context(effective, plan), [effective, plan])
  const qmap = useMemo(
    () => new Map(cfg.blocks.flatMap((b) => b.questions.map((q) => [q.id, q]))),
    [cfg],
  )
  const vis = new Set(visible)
  const blocks = cfg.blocks.filter((b) => b.questions.some((q) => vis.has(q.id)))
  const screens = blocks.flatMap((b) => (b.id === AFTER ? [b.id, SUMMARY] : [b.id]))
  const answered = visible.filter((id) => isAnswered(qmap.get(id)!, answers[id])).length

  const firstOpen = () => {
    const b = blocks.find((b) =>
      b.questions.some((q) => vis.has(q.id) && !isAnswered(q, answers[q.id])),
    )
    return b?.id ?? screens[0]
  }
  // без ?b= раздел выбираем один раз, иначе ответ на последний вопрос сам перекинет дальше
  const [entry] = useState(firstOpen)
  const target = search.get("b")
  const requested = target === "last" ? screens.at(-1) : target
  const current =
    requested && screens.includes(requested)
      ? requested
      : screens.includes(entry)
        ? entry
        : firstOpen()
  const i = screens.indexOf(current)
  const block = blocks.find((b) => b.id === current)
  const questions = block ? block.questions.filter((q) => vis.has(q.id)) : []
  const missing = questions.filter((q) => q.required && !isAnswered(q, answers[q.id]))

  // время в разделе; раздел мог открыться повторно, поэтому считаем от последнего входа
  const opened = useRef<{ block: string; at: number } | null>(null)
  useEffect(() => {
    if (opened.current?.block === current) return
    if (current === SUMMARY) {
      opened.current = null
      return
    }
    opened.current = { block: current, at: Date.now() }
    track("brief_block_started", { block: current }, projectId)
  }, [current, projectId])
  const blockDone = () => {
    if (!opened.current || opened.current.block !== current) return
    const seconds = Math.round((Date.now() - opened.current.at) / 1000)
    opened.current = null
    track("brief_block_done", { block: current, seconds }, projectId)
  }

  // непринятый ответ показываем там, где он стоит; обрыв связи дальше идти не мешает
  const rejectedBlock = (ids: string[]) =>
    blocks.find((b) => b.questions.some((q) => ids.includes(q.id)))?.id
  const notSaved = () => {
    const at = rejectedBlock(refusedNow())
    if (at && at !== current) void go(at)
    toast.error(
      at
        ? "Один ответ не подошёл. Исправьте его, и мы всё сохраним"
        : "Нет связи с сервером. Ответы целы на этом устройстве, отправим их, когда связь появится",
      { id: "brief-save" },
    )
  }

  const go = async (to: string) => {
    void flush()
    setShowErrors(false)
    router.push(`/app/p/${projectId}/brief?b=${to}`, { scroll: true })
  }

  const next = async () => {
    if (missing.length) {
      setShowErrors(true)
      document
        .querySelector(`[data-question="${missing[0].id}"]`)
        ?.scrollIntoView({ behavior: "smooth" })
      return
    }
    if (i < screens.length - 1) {
      blockDone()
      return go(screens[i + 1])
    }
    setFinishing(true)
    await uploadsSettled()
    const ok = await flush()
    setFinishing(false)
    if (!ok) return notSaved()
    complete.mutate(undefined, {
      onSuccess: (r) => {
        blockDone()
        router.push(`/app/p/${projectId}/${r.next_route}`)
      },
      onError: (e) => {
        const miss =
          e instanceof ApiError ? (e.details?.required_missing as string[] | undefined) : undefined
        const b = miss?.length
          ? cfg.blocks.find((b) => b.questions.some((q) => q.id === miss[0]))
          : undefined
        toast.error(errorMessage(e))
        if (b) void go(b.id)
      },
    })
  }

  const d = ctx.derived
  const roomsCount = plan.rooms_count as number | undefined

  const leave = async (href: string) => {
    if (await flush()) {
      if (href === "/app") track("brief_abandoned", { block: current }, projectId)
      router.push(href)
    } else notSaved()
  }

  return (
    <section className={step.step}>
      <div className={step.intro}>
        <h2 className={step.title} key={`title-${current}`}>
          {current === SUMMARY ? "Что мы поняли про вашу квартиру" : block?.title}
        </h2>
        <div className={s.stats}>
          <span>
            Раздел {i + 1} из {screens.length}
          </span>
          <span aria-live="polite">
            Ответов {answered} из {visible.length}
          </span>
        </div>
        <div
          className={s.meter}
          role="progressbar"
          aria-label="Разделы анкеты"
          aria-valuenow={i + 1}
          aria-valuemin={1}
          aria-valuemax={screens.length}
        >
          {screens.map((id, index) => (
            <span key={id} data-filled={index <= i} />
          ))}
        </div>
        <div className={s.save}>
          <button
            type="button"
            className={step.link}
            disabled={status === "saving" || waiting}
            onClick={() => void leave("/app")}
          >
            Сохранить и выйти
          </button>
          <span role="status" data-problem={status === "offline" || status === "error"}>
            {status === "saving"
              ? "Сохраняем…"
              : status === "offline"
                ? "Нет связи. Ответы целы, отправим их позже"
                : status === "error"
                  ? "Не сохранилось"
                  : status === "saved"
                    ? "Сохранено"
                    : ""}
          </span>
        </div>
      </div>
      <div key={current} className={step.body}>
        {current === SUMMARY ? (
          <div className={s.summary}>
            <ul>
              <li>
                Живут {d.people_count} {plural(d.people_count, "человек", "человека", "человек")}
                {d.kids_count ? `, из них детей: ${d.kids_count}` : ""}
              </li>
              <li>Нужно отдельных комнат, включая гостиную: {d.rooms_needed}</li>
              <li>
                {roomsCount == null
                  ? "План ещё проверяется"
                  : `Жилых комнат в плане: ${roomsCount}`}
              </li>
            </ul>
            {roomsCount != null && d.rooms_needed > roomsCount && (
              <p className={s.warning} role="note">
                Комнат меньше, чем нужно. После анкеты покажем, где помогут перегородки, зонирование
                или мебель-трансформер.
              </p>
            )}
            <p>Дальше поговорим о стиле и о том, как вы будете пользоваться каждой комнатой.</p>
          </div>
        ) : (
          questions.map((q) => (
            <div className={step.item} key={q.id}>
              <QuestionView
                q={q}
                cfg={cfg}
                ctx={ctx}
                value={answers[q.id]}
                onChange={(v) => set(q.id, v)}
                error={
                  rejected[q.id] ??
                  (showErrors && missing.includes(q) ? "Ответьте на этот вопрос" : undefined)
                }
              />
            </div>
          ))
        )}
      </div>
      <StepNavigation
        current={2}
        back={
          <button
            type="button"

            disabled={waiting || (i === 0 && status === "saving")}
            onClick={() => (i > 0 ? go(screens[i - 1]) : leave(`/app/p/${projectId}/plan/review`))}
          >
            <ArrowLeft size={17} aria-hidden /> Назад
          </button>
        }
        next={
          <button type="button" onClick={next} disabled={waiting}>
            {i < screens.length - 1 ? "Дальше" : waiting ? "Сохраняем…" : "Готово"}
            <ArrowRight size={19} aria-hidden />
          </button>
        }
      />
    </section>
  )
}
