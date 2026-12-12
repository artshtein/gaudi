"use client"

import Link from "next/link"
import { Suspense } from "react"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { Badge } from "@/components/ui/badge"
import { buttonVariants } from "@/components/ui/button"
import { Card, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { useForcedState } from "@/features/dev/model/use-forced-state"
import { useProjects } from "@/features/projects/model/hooks"
import { CITY_LABELS, projectHref } from "@/features/projects/model/routes"
import { errorMessage } from "@/lib/http"

function Projects() {
  const q = useProjects()
  const forced = useForcedState()
  const newButton = (
    <Link href="/app/new" className={buttonVariants()}>
      Новый проект
    </Link>
  )

  let body: React.ReactNode
  if (forced === "loading" || (!forced && q.isPending)) body = <LoadingState />
  else if (forced === "error" || (!forced && q.isError))
    body = (
      <ErrorState
        message={q.error ? errorMessage(q.error) : "Ошибка для проверки вёрстки"}
        onRetry={() => q.refetch()}
      />
    )
  else if (forced === "empty" || !q.data?.length)
    body = (
      <EmptyState
        title="Проектов пока нет"
        text="Создайте первый: начнём с плана квартиры."
        action={newButton}
      />
    )
  else
    body = (
      <ul className="grid gap-4 sm:grid-cols-2">
        {q.data.map((p) => (
          <li key={p.id}>
            <Card>
              <CardHeader>
                <CardTitle>{p.title}</CardTitle>
                <CardDescription>
                  {[CITY_LABELS[p.city], p.address].filter(Boolean).join(", ")}
                </CardDescription>
              </CardHeader>
              <div className="space-y-2 px-6 text-sm">
                <Badge variant="secondary">{p.status_label}</Badge>
                <div className="flex items-center gap-3">
                  <Progress value={(p.step.index / p.step.total) * 100} className="flex-1" />
                  <span className="whitespace-nowrap text-muted-foreground">
                    Шаг {p.step.index} из {p.step.total}
                  </span>
                </div>
              </div>
              <CardFooter>
                <Link href={projectHref(p)} className={buttonVariants()}>
                  Продолжить
                </Link>
              </CardFooter>
            </Card>
          </li>
        ))}
      </ul>
    )

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">Мои проекты</h1>
        {q.data?.length ? newButton : null}
      </div>
      {body}
    </div>
  )
}

export default function ProjectsPage() {
  return (
    <Suspense>
      <Projects />
    </Suspense>
  )
}
