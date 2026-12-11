"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { use, useEffect } from "react"
import { toast } from "sonner"

import { ErrorState, LoadingState } from "@/components/screen-states"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Collage } from "@/features/concepts/components/concept-card"
import { PlanPreview } from "@/features/editor/components/plan-svg"
import { normalize } from "@/features/editor/geometry"
import { useCreateOrder, useFinish } from "@/features/order/model/hooks"
import { ApiError, errorMessage } from "@/lib/http"
import { plural } from "@/lib/plural"

const BACK: Record<string, string> = {
  concept_not_selected: "concepts",
  tz_not_confirmed: "tz",
  brief_not_done: "brief",
  plan_not_confirmed: "plan",
}
const STAGE = { base: "Планировка и концепция", tech: "Рабочие чертежи" } as const

export default function FinishPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const q = useFinish(id)
  const order = useCreateOrder(id)
  const back = q.error instanceof ApiError ? BACK[q.error.code] : undefined

  useEffect(() => {
    if (back) router.replace(`/app/p/${id}/${back}`)
  }, [back, id, router])

  if (q.isPending || back) return <LoadingState rows={3} />
  if (q.isError) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
  const f = q.data
  const ordered = f.order !== null

  return (
    <section className="space-y-6">
      <div>
        <h2 className="text-xl font-medium">Всё готово к созданию проекта</h2>
        <p className="text-sm text-muted-foreground">
          Проверьте итог. После нажатия кнопки план, анкету и концепцию поменять будет нельзя.
        </p>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader className="flex flex-row items-baseline justify-between gap-2">
            <CardTitle className="text-base">
              План, {f.total_area_m2.toLocaleString("ru-RU")} м²
            </CardTitle>
            {!ordered && (
              <Link
                href={`/app/p/${id}/plan/review`}
                className="text-sm underline underline-offset-2"
              >
                Изменить
              </Link>
            )}
          </CardHeader>
          <CardContent>
            <PlanPreview model={normalize(f.apartment as never)} className="aspect-[4/3] w-full" />
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="flex flex-row items-baseline justify-between gap-2">
            <CardTitle className="text-base">Концепция «{f.concept.name}»</CardTitle>
            {!ordered && (
              <Link href={`/app/p/${id}/concepts`} className="text-sm underline underline-offset-2">
                Изменить
              </Link>
            )}
          </CardHeader>
          <CardContent className="space-y-3">
            <Collage c={f.concept.collages[0]} />
            <div className="flex gap-1" aria-label="Палитра">
              {f.concept.palette.map((c) => (
                <span
                  key={c.hex}
                  title={c.name}
                  className="h-6 flex-1 rounded border"
                  style={{ background: c.hex }}
                />
              ))}
            </div>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex flex-row items-baseline justify-between gap-2">
          <CardTitle className="text-base">Главное из задания</CardTitle>
          {!ordered && (
            <Link href={`/app/p/${id}/tz`} className="text-sm underline underline-offset-2">
              Всё задание
            </Link>
          )}
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-2">
          {f.highlights.map((h) => (
            <div key={h.title}>
              <p className="text-sm font-medium">{h.title}</p>
              <ul className="list-disc pl-5 text-sm">
                {h.items.map((i) => (
                  <li key={i}>{i}</li>
                ))}
              </ul>
            </div>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            Что будет в проекте: {f.sheets_total}{" "}
            {plural(f.sheets_total, "лист", "листа", "листов")} {f.sheet_format}
          </CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-2">
          {(["base", "tech"] as const).map((stage) => (
            <div key={stage}>
              <p className="text-sm font-medium">{STAGE[stage]}</p>
              <ol className="mt-1 space-y-0.5 text-sm" data-stage={stage}>
                {f.sheets
                  .filter((s) => s.stage === stage)
                  .map((s) => (
                    <li key={s.number} className="flex gap-2">
                      <span className="w-12 shrink-0 whitespace-nowrap text-muted-foreground">
                        {s.number}
                      </span>
                      <span>
                        {s.title}
                        {s.scale && <span className="text-muted-foreground">, {s.scale}</span>}
                      </span>
                    </li>
                  ))}
              </ol>
            </div>
          ))}
        </CardContent>
      </Card>

      <div className="sticky bottom-0 flex justify-end border-t bg-background py-3">
        {ordered ? (
          <Button onClick={() => router.push(`/app/p/${id}/order`)}>К статусу заказа</Button>
        ) : (
          <Button
            disabled={order.isPending}
            onClick={() =>
              order.mutate(undefined, {
                onSuccess: () => router.push(`/app/p/${id}/order`),
                onError: (e) => toast.error(errorMessage(e)),
              })
            }
          >
            {order.isPending ? "Создаём…" : "Создать проект"}
          </Button>
        )}
      </div>
    </section>
  )
}
