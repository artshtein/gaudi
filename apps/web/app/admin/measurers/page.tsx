"use client"

import { useState } from "react"
import { toast } from "sonner"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { NativeSelect } from "@/components/ui/native-select"
import {
  CITY,
  MEASURER_STATUS,
  fmtDate,
  useMeasurers,
  usePatchMeasurer,
} from "@/features/admin/model/hooks"
import { errorMessage } from "@/lib/http"

export default function AdminMeasurers() {
  const [status, setStatus] = useState("new")
  const q = useMeasurers(status)
  const patch = usePatchMeasurer()

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-medium">Заявки на обмер</h1>
        <NativeSelect
          aria-label="Фильтр"
          className="w-48"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
        >
          <option value="">Все</option>
          {Object.entries(MEASURER_STATUS).map(([k, v]) => (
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
        <EmptyState title="Заявок нет" text="Здесь появятся клиенты, которым нужен обмерщик." />
      ) : (
        <ul className="divide-y rounded-xl border">
          {q.data.map((m) => (
            <li
              key={m.id}
              data-request={m.id}
              className="flex flex-wrap items-center gap-3 p-3 text-sm"
            >
              <div className="min-w-0 flex-1">
                <p className="font-medium">
                  {m.phone} · {m.address}
                </p>
                <p className="text-muted-foreground">
                  {CITY[m.city] ?? m.city} · {fmtDate(m.created_at)}
                  {m.preferred_time ? ` · удобно: ${m.preferred_time}` : ""}
                </p>
                {m.comment && <p className="text-muted-foreground">{m.comment}</p>}
              </div>
              <NativeSelect
                aria-label="Статус заявки"
                className="w-40"
                value={m.status}
                disabled={patch.isPending}
                onChange={(e) =>
                  patch.mutate(
                    { id: m.id, status: e.target.value },
                    { onError: (err) => toast.error(errorMessage(err)) },
                  )
                }
              >
                {Object.entries(MEASURER_STATUS).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </NativeSelect>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
