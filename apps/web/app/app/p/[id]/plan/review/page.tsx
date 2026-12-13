"use client"

import { useRouter } from "next/navigation"
import { use, useEffect, useState } from "react"
import { toast } from "sonner"

import { ErrorState, LoadingState } from "@/components/screen-states"
import { Button } from "@/components/ui/button"
import { PlanEditor } from "@/features/editor/components/plan-editor"
import { normalize } from "@/features/editor/geometry"
import { useApartment, useConfirmPlan, useEditorSync } from "@/features/editor/model/hooks"
import { useEditor } from "@/features/editor/model/store"
import { usePlan } from "@/features/plan/model/hooks"
import { ApiError, errorMessage } from "@/lib/http"

export default function ReviewPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const q = useApartment(id)
  const confirm = useConfirmPlan(id)
  const plan = usePlan(id)
  const recognized = plan.data?.issues ?? []
  const { save } = useEditorSync(id)
  const issues = useEditor((s) => s.issues)
  const status = useEditor((s) => s.status)
  const loaded = useEditor((s) => s.model !== null)
  const [ackWarnings, setAck] = useState(false)

  useEffect(() => {
    if (q.data) {
      useEditor.getState().load(normalize(q.data.model), q.data.version, q.data.status)
      useEditor.getState().setIssues(q.data.issues)
    }
    return () => useEditor.getState().load(null as never, 0, "draft")
    // загружаем один раз на версию с сервера
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q.data?.version, q.dataUpdatedAt])

  if (q.isPending) return <LoadingState rows={2} />
  if (q.isError) {
    if (q.error instanceof ApiError && q.error.status === 404) {
      router.replace(`/app/p/${id}/plan`)
      return <LoadingState rows={1} />
    }
    return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
  }
  if (!loaded) return <LoadingState rows={2} />

  const errors = issues.filter((i) => i.level === "error").length
  const warnings = issues.filter((i) => i.level === "warning").length

  const onConfirm = async () => {
    let ok = await save()
    if (ok && useEditor.getState().dirty) ok = await save() // правили во время сохранения
    if (!ok || useEditor.getState().dirty) {
      toast.error("Не получилось сохранить план. Попробуйте ещё раз")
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
    <section className="space-y-3">
      <div>
        <h2 className="text-xl font-medium">Проверьте план</h2>
        <p className="text-sm text-muted-foreground">
          Сверьте размеры с документами. Поправить можно длину стен, проёмы, типы помещений, стояки
          и щиток.
        </p>
      </div>
      {status !== "confirmed" && recognized.length > 0 && (
        <div className="rounded border border-amber-300 bg-amber-50 p-3 text-sm">
          <p className="font-medium">Мы распознали план сами. Посмотрите внимательнее:</p>
          <ul className="mt-1 list-disc pl-5">
            {recognized.map((i, k) => (
              <li key={`${i.code}-${i.element_id ?? k}`}>{i.text}</li>
            ))}
          </ul>
        </div>
      )}
      <PlanEditor
        projectId={id}
        underlayUrl={q.data.underlay_url}
        recognitionMarks={
          status === "confirmed"
            ? []
            : recognized.flatMap((i) => (i.element_id ? [i.element_id] : []))
        }
        footer={
          <div className="space-y-2 border-t pt-3">
            {status === "confirmed" ? (
              <>
                <p className="text-sm">План подтверждён.</p>
                <Button onClick={() => router.push(`/app/p/${id}/brief`)}>Дальше, к анкете</Button>
              </>
            ) : (
              <>
                {errors > 0 && (
                  <p className="text-sm text-destructive">Исправьте ошибки: {errors}</p>
                )}
                {errors === 0 && warnings > 0 && (
                  <label className="flex items-start gap-2 text-sm">
                    <input
                      type="checkbox"
                      checked={ackWarnings}
                      onChange={(e) => setAck(e.target.checked)}
                    />
                    Предупреждения ({warnings}) проверил, всё верно
                  </label>
                )}
                <Button
                  className="w-full"
                  disabled={errors > 0 || (warnings > 0 && !ackWarnings) || confirm.isPending}
                  onClick={onConfirm}
                >
                  План верный
                </Button>
              </>
            )}
          </div>
        }
      />
    </section>
  )
}
