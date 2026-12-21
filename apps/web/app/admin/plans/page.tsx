"use client"

import Link from "next/link"
import { useState } from "react"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { buttonVariants } from "@/components/ui/button"
import { Select } from "@/components/ui/select"
import { CITY, fmtDate, usePlanJobs } from "@/features/admin/model/hooks"
import { errorMessage } from "@/lib/http"

import { ItemTitle, Records, Status } from "../records"

const FILTER = { needs_operator: "Ждут инженера", done: "Готовые", all: "Все" } as const

export default function AdminPlans() {
  const [status, setStatus] = useState<keyof typeof FILTER>("needs_operator")
  const q = usePlanJobs(status)

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-medium">Очередь планов</h1>
        <Select
          aria-label="Фильтр"
          className="w-48"
          value={status}
          onValueChange={(value) => setStatus(value as keyof typeof FILTER)}
          items={Object.entries(FILTER).map(([value, label]) => ({ value, label }))}
        />
      </div>
      {q.isPending ? (
        <LoadingState rows={3} />
      ) : q.isError ? (
        <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
      ) : q.data.length === 0 ? (
        <EmptyState
          title="Очередь пустая"
          text="Новые планы появятся здесь, список обновляется сам."
        />
      ) : (
        <Records kind="plans" columns={["Проект", "В очереди с", "Статус", "Действие"]}>
          {q.data.map((j) => (
            <li key={j.id} data-job={j.id}>
              <ItemTitle description={CITY[j.city] ?? j.city}>{j.project_title}</ItemTitle>
              <span className="text-muted-foreground">{fmtDate(j.created_at)}</span>
              <Status value={j.status}>
                {j.status === "needs_operator"
                  ? j.has_apartment
                    ? "В работе"
                    : "Ждёт инженера"
                  : "Готов"}
              </Status>
              {j.status === "needs_operator" ? (
                <Link
                  href={`/admin/plans/${j.id}?project=${j.project_id}`}
                  className={buttonVariants({ size: "sm" })}
                >
                  Открыть
                </Link>
              ) : (
                <span className="text-muted-foreground">Завершено</span>
              )}
            </li>
          ))}
        </Records>
      )}
    </section>
  )
}
