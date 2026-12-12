"use client"

import Link from "next/link"
import { useState } from "react"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { buttonVariants } from "@/components/ui/button"
import { NativeSelect } from "@/components/ui/native-select"
import { CITY, fmtDate, usePlanJobs } from "@/features/admin/model/hooks"
import { errorMessage } from "@/lib/http"

const FILTER = { needs_operator: "Ждут инженера", done: "Готовые", all: "Все" } as const

export default function AdminPlans() {
  const [status, setStatus] = useState<keyof typeof FILTER>("needs_operator")
  const q = usePlanJobs(status)

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-medium">Очередь планов</h1>
        <NativeSelect
          aria-label="Фильтр"
          className="w-48"
          value={status}
          onChange={(e) => setStatus(e.target.value as keyof typeof FILTER)}
        >
          {Object.entries(FILTER).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </NativeSelect>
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
        <ul className="divide-y rounded-xl border">
          {q.data.map((j) => (
            <li
              key={j.id}
              data-job={j.id}
              className="flex flex-wrap items-center gap-3 p-3 text-sm"
            >
              <div className="min-w-0 flex-1">
                <p className="font-medium">{j.project_title}</p>
                <p className="text-muted-foreground">
                  {CITY[j.city] ?? j.city} · {fmtDate(j.created_at)} ·{" "}
                  {j.has_apartment ? "в работе" : "не начат"}
                </p>
              </div>
              {j.status === "needs_operator" ? (
                <Link
                  href={`/admin/plans/${j.id}?project=${j.project_id}`}
                  className={buttonVariants({ size: "sm" })}
                >
                  Открыть
                </Link>
              ) : (
                <span className="text-muted-foreground">Готов</span>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
