"use client"

import { useState } from "react"
import { toast } from "sonner"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { Select } from "@/components/ui/select"
import {
  CITY,
  MEASURER_STATUS,
  fmtDate,
  useMeasurers,
  usePatchMeasurer,
} from "@/features/admin/model/hooks"
import { errorMessage } from "@/lib/http"

import { ItemTitle, Records } from "../records"

const statuses = Object.entries(MEASURER_STATUS).map(([value, label]) => ({ value, label }))

export default function AdminMeasurers() {
  const [status, setStatus] = useState("new")
  const q = useMeasurers(status)
  const patch = usePatchMeasurer()

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-medium">Заявки на обмер</h1>
        <Select
          aria-label="Фильтр"
          className="w-48"
          value={status}
          onValueChange={setStatus}
          items={[{ value: "", label: "Все" }, ...statuses]}
        />
      </div>
      {q.isPending ? (
        <LoadingState rows={3} />
      ) : q.isError ? (
        <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
      ) : q.data.length === 0 ? (
        <EmptyState title="Заявок нет" text="Здесь появятся клиенты, которым нужен обмерщик." />
      ) : (
        <Records kind="measurers" columns={["Контакты", "Адрес", "Удобное время", "Статус"]}>
          {q.data.map((m) => (
            <li key={m.id} data-request={m.id}>
              <ItemTitle description={fmtDate(m.created_at)}>{m.phone}</ItemTitle>
              <ItemTitle description={CITY[m.city] ?? m.city}>{m.address}</ItemTitle>
              <span>{m.preferred_time || "Не указано"}</span>
              <Select
                aria-label="Статус заявки"
                className="w-40"
                value={m.status}
                disabled={patch.isPending}
                onValueChange={(value) =>
                  patch.mutate(
                    { id: m.id, status: value },
                    { onError: (err) => toast.error(errorMessage(err)) },
                  )
                }
                items={statuses}
              />
              {m.comment && <p className="col-span-full text-muted-foreground">{m.comment}</p>}
            </li>
          ))}
        </Records>
      )}
    </section>
  )
}
