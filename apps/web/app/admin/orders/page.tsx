"use client"

import Link from "next/link"
import { useState } from "react"
import { toast } from "sonner"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { Button } from "@/components/ui/button"
import { NativeSelect } from "@/components/ui/native-select"
import {
  CITY,
  ORDER_FINAL,
  ORDER_STATUS,
  fmtDate,
  useAdminOrders,
  usePatchOrder,
} from "@/features/admin/model/hooks"
import { errorMessage } from "@/lib/http"

export default function AdminOrders() {
  const [status, setStatus] = useState("")
  const [confirm, setConfirm] = useState<string | null>(null)
  const q = useAdminOrders(status)
  const patch = usePatchOrder()

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-medium">Заказы</h1>
        <NativeSelect
          aria-label="Фильтр"
          className="w-48"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
        >
          <option value="">Все</option>
          {Object.entries(ORDER_STATUS).map(([k, v]) => (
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
          title="Заказов нет"
          text="Заказ появится, когда клиент нажмёт «Создать проект»."
        />
      ) : (
        <ul className="divide-y rounded-xl border">
          {q.data.map((o) => (
            <li
              key={o.id}
              data-order={o.id}
              className="flex flex-wrap items-center gap-3 p-3 text-sm"
            >
              <div className="min-w-0 flex-1">
                <p className="font-medium">
                  {o.project_title} · {o.concept_name}
                </p>
                <p className="text-muted-foreground">
                  {CITY[o.city] ?? o.city} · {o.total_area_m2.toLocaleString("ru-RU")} м² ·{" "}
                  {fmtDate(o.created_at)}
                </p>
              </div>
              <Link href={`/admin/orders/${o.id}`} className="underline underline-offset-2">
                Проверка
              </Link>
              <a
                href={`/api/v1/admin/orders/${o.id}/package`}
                download
                className="underline underline-offset-2"
              >
                Скачать JSON
              </a>
              <span data-status={o.status} className="w-36">
                {ORDER_STATUS[o.status] ?? o.status}
              </span>
              {!ORDER_FINAL.includes(o.status) &&
                (confirm === o.id ? (
                  <span className="flex items-center gap-2">
                    <span className="text-muted-foreground">Вернуть заказ будет нельзя</span>
                    <Button
                      variant="destructive"
                      size="sm"
                      disabled={patch.isPending}
                      onClick={() =>
                        patch.mutate(
                          { id: o.id, status: "cancelled" },
                          {
                            onError: (err) => toast.error(errorMessage(err)),
                            onSettled: () => setConfirm(null),
                          },
                        )
                      }
                    >
                      Да, отменить
                    </Button>
                    <Button variant="ghost" size="sm" onClick={() => setConfirm(null)}>
                      Не отменять
                    </Button>
                  </span>
                ) : (
                  <Button variant="outline" size="sm" onClick={() => setConfirm(o.id)}>
                    Отменить заказ
                  </Button>
                ))}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
