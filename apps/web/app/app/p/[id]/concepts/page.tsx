"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { use, useEffect } from "react"
import { toast } from "sonner"

import { ErrorState, LoadingState } from "@/components/screen-states"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { ConceptCard } from "@/features/concepts/components/concept-card"
import { useConcepts, useMoreConcepts, useSelectConcept } from "@/features/concepts/model/hooks"
import { ApiError, errorMessage } from "@/lib/http"

export default function ConceptsPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const q = useConcepts(id)
  const more = useMoreConcepts(id)
  const sel = useSelectConcept(id)
  const notReady = q.error instanceof ApiError && q.error.code === "tz_not_confirmed"

  useEffect(() => {
    if (notReady) router.replace(`/app/p/${id}/tz`)
  }, [notReady, id, router])

  if (q.isPending || notReady) return <LoadingState rows={3} />
  if (q.isError) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
  const d = q.data

  return (
    <section className="space-y-6">
      <div>
        <h2 className="text-xl font-medium">Выберите концепцию</h2>
        <p className="text-sm text-muted-foreground">
          Подобрали три варианта по вашей анкете. Картинки появятся позже, палитра и материалы уже
          настоящие.
        </p>
      </div>
      {d.chosen && !d.offered.some((c) => c.slug === d.chosen_slug) && (
        <Alert>
          <AlertDescription>
            Вы выбрали «{d.chosen.name}» из прошлой подборки.
            <Button size="sm" className="ml-3" onClick={() => router.push(`/app/p/${id}/finish`)}>
              Дальше
            </Button>
          </AlertDescription>
        </Alert>
      )}
      <ul className="grid gap-4 lg:grid-cols-3">
        {d.offered.map((c) => (
          <li key={c.slug}>
            <ConceptCard
              c={c}
              chosen={c.slug === d.chosen_slug}
              busy={sel.isPending}
              onSelect={() =>
                sel.mutate(c.slug, {
                  onSuccess: () => router.push(`/app/p/${id}/finish`),
                  onError: (e) => toast.error(errorMessage(e)),
                })
              }
            />
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-3">
        {d.rounds_left > 0 ? (
          <Button
            variant="outline"
            disabled={more.isPending}
            onClick={() => more.mutate(undefined, { onError: (e) => toast.error(errorMessage(e)) })}
          >
            Не нравится ни одна
          </Button>
        ) : (
          <p className="text-sm text-muted-foreground">
            Это все подходящие варианты.{" "}
            <Link href={`/app/p/${id}/brief?b=b14_style`} className="underline underline-offset-2">
              Уточните стиль в анкете
            </Link>
            , и мы подберём заново.
          </p>
        )}
        <span className="text-xs text-muted-foreground">Подборка {d.round} из 3</span>
      </div>
    </section>
  )
}
