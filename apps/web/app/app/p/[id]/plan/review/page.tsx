"use client"

import { ArrowDown, ArrowLeft, ArrowRight } from "lucide-react"
import { useRouter } from "next/navigation"
import { use, useEffect, useState, useTransition } from "react"
import { toast } from "sonner"

import { ErrorState, LoadingState } from "@/components/screen-states"
import { StepNavigation } from "@/components/step-navigation"
import { PlanEditor } from "@/features/editor/components/plan-editor"
import { normalize } from "@/features/editor/geometry"
import { useApartment, useConfirmPlan, useEditorSync } from "@/features/editor/model/hooks"
import { useEditor } from "@/features/editor/model/store"
import { usePlan } from "@/features/plan/model/hooks"
import { ApiError, errorMessage } from "@/lib/http"

import { DownloadPlan } from "./download-plan"
import s from "./review.module.css"

export default function ReviewPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const q = useApartment(id)
  const confirm = useConfirmPlan(id)
  const plan = usePlan(id)
  const planIssues = plan.data?.issues ?? []
  // про масштаб говорит сам редактор: там же, где его задают
  const recognized = planIssues.filter((i) => i.code !== "scale_guess")
  const { save } = useEditorSync(id)
  const issues = useEditor((s) => s.issues)
  const status = useEditor((s) => s.status)
  const loaded = useEditor((s) => s.model !== null)
  const [ackWarnings, setAck] = useState(false)
  const [leaving, startLeaving] = useTransition()

  useEffect(() => {
    if (q.data) {
      useEditor.getState().load(normalize(q.data.model), q.data.version, q.data.status)
      useEditor.getState().setIssues(q.data.issues)
    }
    return () => useEditor.getState().load(null as never, 0, "draft")
    // загружаем один раз на версию с сервера
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q.data?.version, q.dataUpdatedAt])

  const missing = q.isError && q.error instanceof ApiError && q.error.status === 404
  useEffect(() => {
    if (missing) router.replace(`/app/p/${id}/plan`)
  }, [missing, id, router])

  if (q.isPending || missing) return <LoadingState rows={2} />
  if (q.isError) {
    return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
  }
  if (!loaded) return <LoadingState rows={2} />

  const errors = issues.filter((i) => i.level === "error").length
  const warnings = issues.filter((i) => i.level === "warning").length

  const confirmed = status === "confirmed"
  const blocked = !confirmed && (errors > 0 || (warnings > 0 && !ackWarnings))
  const busy = leaving || confirm.isPending
  const saveAll = async () => {
    let ok = await save()
    if (ok && useEditor.getState().dirty) ok = await save() // правили во время сохранения
    return ok && !useEditor.getState().dirty
  }
  const onLeave = async (direction: "back" | "confirm") => {
    if (!(await saveAll())) {
      toast.error("Не получилось сохранить план. Попробуйте ещё раз")
      return
    }
    if (direction === "back") {
      router.push(`/app/p/${id}/plan`)
      return
    }
    const v = useEditor.getState().version
    confirm.mutate(v, {
      onSuccess: () => {
        toast.success("План сохранён")
        router.push(`/app/p/${id}/brief`)
      },
      onError: (e) => toast.error(errorMessage(e)),
    })
  }

  return (
    <>
      <section className={s.review}>
        <div className={s.intro}>
          <h2>Проверьте план</h2>
          {blocked ? (
            <a id="plan-hint" href="#plan-check" className={s.hint}>
              {errors > 0 ? "Исправьте ошибки на плане" : "Проверьте предупреждения"}
              <ArrowDown size={17} aria-hidden />
            </a>
          ) : (
            <p>
              Сверьте план с документами на квартиру. Проверьте длину стен, расположение проёмов,
              стояков и щитка.
            </p>
          )}
        </div>
        {!confirmed && recognized.length > 0 && (
          <div className={s.recognition}>
            <p className="font-medium">Мы распознали план сами. Посмотрите внимательнее:</p>
            <ul className="mt-1 list-disc pl-5">
              {recognized.map((i, k) => (
                <li key={`${i.code}-${i.element_id ?? k}`}>{i.text}</li>
              ))}
            </ul>
          </div>
        )}
        <PlanEditor
          showZoom
          scaleGuessed={!confirmed && planIssues.length > recognized.length}
          projectId={id}
          underlayUrl={q.data.underlay_url}
          recognitionMarks={
            confirmed ? [] : recognized.flatMap((i) => (i.element_id ? [i.element_id] : []))
          }
          footer={
            <div id="plan-check" className={s.footer}>
              {confirmed ? (
                <p>План подтверждён.</p>
              ) : errors > 0 ? (
                <p className="text-destructive">Исправьте ошибки: {errors}</p>
              ) : warnings > 0 ? (
                <label className="flex items-start gap-2">
                  <input
                    type="checkbox"
                    checked={ackWarnings}
                    onChange={(e) => setAck(e.target.checked)}
                  />
                  Предупреждения ({warnings}) проверил, всё верно
                </label>
              ) : null}
              <DownloadPlan projectId={id} save={saveAll} />
            </div>
          }
        />
      </section>
      <StepNavigation
        current={1}
        back={
          <button type="button" disabled={busy} onClick={() => startLeaving(() => onLeave("back"))}>
            <ArrowLeft size={17} aria-hidden /> Назад
          </button>
        }
        next={
          <button
            type="button"
            disabled={busy || blocked}
            aria-describedby={blocked ? "plan-hint" : undefined}
            onClick={() =>
              confirmed ? router.push(`/app/p/${id}/brief`) : startLeaving(() => onLeave("confirm"))
            }
          >
            {confirmed ? "Дальше, к анкете" : "План верный"} <ArrowRight size={19} aria-hidden />
          </button>
        }
      />
    </>
  )
}
