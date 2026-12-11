"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { use, useEffect } from "react"
import { toast } from "sonner"

import { ErrorState, LoadingState } from "@/components/screen-states"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { ConflictCard } from "@/features/tz/components/conflict-card"
import { useConfirmTz, useResolve, useTz } from "@/features/tz/model/hooks"
import { ApiError, errorMessage } from "@/lib/http"

const REDIRECT: Record<string, string> = { brief_not_done: "brief", plan_not_confirmed: "plan" }

export default function TzPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const tz = useTz(id)
  const resolve = useResolve(id)
  const confirm = useConfirmTz(id)
  const redirect = tz.error instanceof ApiError ? REDIRECT[tz.error.code] : undefined

  useEffect(() => {
    if (redirect) router.replace(`/app/p/${id}/${redirect}`)
  }, [redirect, id, router])

  if (tz.isPending || redirect) return <LoadingState />
  if (tz.isError)
    return <ErrorState message={errorMessage(tz.error)} onRetry={() => tz.refetch()} />
  const t = tz.data
  const left = t.unresolved.length

  return (
    <section className="max-w-3xl space-y-6">
      <div>
        <h2 className="text-xl font-medium">Техническое задание</h2>
        <p className="text-sm text-muted-foreground">
          Проверьте, всё ли мы поняли верно. По этому заданию дизайнер сделает проект.
        </p>
      </div>

      {t.conflicts.length > 0 && (
        <div className="space-y-3">
          <h3 className="font-medium">Что не сходится с квартирой</h3>
          {t.conflicts.map((c) => (
            <ConflictCard
              key={c.id}
              c={c}
              disabled={resolve.isPending}
              onPick={(option_id) =>
                resolve.mutate(
                  { conflict_id: c.id, option_id },
                  { onError: (e) => toast.error(errorMessage(e)) },
                )
              }
            />
          ))}
        </div>
      )}

      <div className="space-y-3">
        {t.sections.map((s) => (
          <Card key={s.id} data-section={s.id}>
            <CardHeader className="flex flex-row items-baseline justify-between gap-2">
              <CardTitle className="text-base">{s.title}</CardTitle>
              {s.edit_block && (
                <Link
                  href={`/app/p/${id}/brief?b=${s.edit_block}`}
                  className="text-sm underline underline-offset-2"
                  aria-label={`Изменить: ${s.title}`}
                >
                  Изменить
                </Link>
              )}
            </CardHeader>
            <CardContent>
              <ul className="list-disc space-y-1 pl-5 text-sm">
                {s.items.map((i) => (
                  <li key={i}>{i}</li>
                ))}
              </ul>
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="sticky bottom-0 flex flex-wrap items-center gap-3 border-t bg-background py-3">
        {t.confirmed ? (
          <>
            <span className="text-sm">Задание подтверждено</span>
            <Button className="ml-auto" onClick={() => router.push(`/app/p/${id}/concepts`)}>
              К концепциям
            </Button>
          </>
        ) : (
          <>
            {left > 0 && (
              <span className="text-sm text-muted-foreground">
                Выберите решение: осталось {left}
              </span>
            )}
            <Button
              className="ml-auto"
              disabled={left > 0 || confirm.isPending}
              onClick={() =>
                confirm.mutate(undefined, {
                  onSuccess: () => router.push(`/app/p/${id}/concepts`),
                  onError: (e) => toast.error(errorMessage(e)),
                })
              }
            >
              ТЗ верное
            </Button>
          </>
        )}
      </div>
    </section>
  )
}
