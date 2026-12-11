"use client"

import { useRouter, useSearchParams } from "next/navigation"
import { useMemo, useState } from "react"
import { toast } from "sonner"

import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Progress } from "@/components/ui/progress"
import { ApiError, errorMessage } from "@/lib/http"

import { context, isAnswered, resolve } from "../logic"
import { useAnswers, useCompleteBrief } from "../model/hooks"
import type { Answers, BriefConfig, PlanVars } from "../types"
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
  const { answers, set, flush, status } = useAnswers(projectId, initial)
  const complete = useCompleteBrief(projectId)
  const [showErrors, setShowErrors] = useState(false)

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
  const current =
    search.get("b") && screens.includes(search.get("b")!) ? search.get("b")! : firstOpen()
  const i = screens.indexOf(current)
  const block = blocks.find((b) => b.id === current)
  const questions = block ? block.questions.filter((q) => vis.has(q.id)) : []
  const missing = questions.filter((q) => q.required && !isAnswered(q, answers[q.id]))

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
    if (i < screens.length - 1) return go(screens[i + 1])
    const ok = await flush()
    if (!ok) return toast.error("Не получилось сохранить ответы. Проверьте интернет")
    complete.mutate(undefined, {
      onSuccess: (r) => router.push(`/app/p/${projectId}/${r.next_route}`),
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

  return (
    <section className="max-w-3xl space-y-6">
      <div className="space-y-2">
        <div className="flex items-baseline justify-between gap-2 text-sm text-muted-foreground">
          <span>
            Раздел {i + 1} из {screens.length}
          </span>
          <span aria-live="polite">
            Ответов {answered} из {visible.length}
            {status === "saving" ? " · сохраняем" : status === "error" ? " · не сохранилось" : ""}
          </span>
        </div>
        <Progress value={(answered / Math.max(1, visible.length)) * 100} aria-label="Заполнено" />
      </div>

      {current === SUMMARY ? (
        <div className="space-y-4">
          <h2 className="text-xl font-medium">Что мы поняли про вашу квартиру</h2>
          <ul className="space-y-1">
            <li>
              Живут: {d.people_count} {plural(d.people_count, "человек", "человека", "человек")}
              {d.kids_count ? `, из них детей: ${d.kids_count}` : ""}
            </li>
            <li>Нужно отдельных комнат, включая гостиную: {d.rooms_needed}</li>
            <li>
              {roomsCount == null ? "План ещё проверяется" : `Жилых комнат в плане: ${roomsCount}`}
            </li>
          </ul>
          {roomsCount != null && d.rooms_needed > roomsCount && (
            <Alert>
              <AlertDescription>
                Комнат в плане меньше, чем нужно. Это решаемо: зонирование, перегородки,
                мебель-трансформер. Варианты покажем после анкеты, а пока продолжим.
              </AlertDescription>
            </Alert>
          )}
          <p className="text-sm text-muted-foreground">
            Дальше про стиль, потом про быт в каждой комнате.
          </p>
        </div>
      ) : (
        block && (
          <div className="space-y-8">
            <h2 className="text-xl font-medium">{block.title}</h2>
            {questions.map((q) => (
              <QuestionView
                key={q.id}
                q={q}
                cfg={cfg}
                ctx={ctx}
                value={answers[q.id]}
                onChange={(v) => set(q.id, v)}
                error={showErrors && missing.includes(q) ? "Ответьте на этот вопрос" : undefined}
              />
            ))}
          </div>
        )
      )}

      <div className="sticky bottom-0 flex gap-2 border-t bg-background py-3">
        {i > 0 && (
          <Button variant="outline" onClick={() => go(screens[i - 1])}>
            Назад
          </Button>
        )}
        <Button className="ml-auto" onClick={next} disabled={complete.isPending}>
          {i < screens.length - 1 ? "Дальше" : complete.isPending ? "Сохраняем…" : "Готово"}
        </Button>
      </div>
    </section>
  )
}
