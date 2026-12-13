"use client"

import { useRouter } from "next/navigation"
import { use, useEffect } from "react"

import { ErrorState, LoadingState } from "@/components/screen-states"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { useManualPlan, usePlan } from "@/features/plan/model/hooks"
import { errorMessage } from "@/lib/http"

const STAGES = ["Масштаб", "Стены", "Двери и окна", "Помещения"]

export default function ProcessingPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const plan = usePlan(id, true)
  const manual = useManualPlan(id)

  useEffect(() => {
    if (plan.data?.has_apartment) router.replace(`/app/p/${id}/plan/review`)
    else if (plan.data && plan.data.pages.length > 1 && plan.data.chosen_page === null)
      router.replace(`/app/p/${id}/plan/upload`)
  }, [plan.data, id, router])

  if (plan.isPending) return <LoadingState rows={1} />
  if (plan.isError)
    return <ErrorState message={errorMessage(plan.error)} onRetry={() => plan.refetch()} />
  const d = plan.data
  const waiting = d.job_status === "queued" || d.job_status === "running"

  return (
    <section className="max-w-2xl space-y-4">
      <h2 className="text-xl font-medium">{waiting ? "Распознаём план" : "План у нас"}</h2>
      {waiting && (
        <ol className="flex gap-2 text-sm text-muted-foreground">
          {STAGES.map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ol>
      )}
      <Card>
        <CardContent className="space-y-4">
          <p>{d.job_message ?? "Ждём файл плана"}</p>
          {d.underlay_url && (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={d.underlay_url}
              alt="Загруженный план"
              className="max-h-80 rounded border object-contain"
            />
          )}
          {(d.job_status === "needs_operator" || d.job_status === "failed") && (
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => router.push(`/app/p/${id}/brief`)}>
                Пока заполнить анкету
              </Button>
              <Button
                variant="outline"
                disabled={manual.isPending}
                onClick={() =>
                  manual.mutate(Boolean(d.underlay_url), {
                    onSuccess: () => router.push(`/app/p/${id}/plan/review`),
                  })
                }
              >
                Нарисовать план самому поверх загруженного
              </Button>
            </div>
          )}
        </CardContent>
      </Card>
    </section>
  )
}
