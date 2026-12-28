"use client"

import { Ban, Download } from "lucide-react"
import Link from "next/link"
import { useState } from "react"
import { toast } from "sonner"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { Button } from "@/components/ui/button"
import { Select } from "@/components/ui/select"
import {
  CITY,
  ORDER_FINAL,
  ORDER_STATUS,
  fmtDate,
  useAdminOrders,
  usePatchOrder,
} from "@/features/admin/model/hooks"
import { errorMessage } from "@/lib/http"

import s from "../admin.module.css"
import { ItemTitle, Records, SearchField, Status } from "../records"

export default function AdminOrders() {
  const [status, setStatus] = useState("")
  const [confirm, setConfirm] = useState<string | null>(null)
  const [query, setQuery] = useState("")
  const q = useAdminOrders(status)
  const patch = usePatchOrder()
  const term = query.trim().toLowerCase()
  const orders = q.data?.filter((o) =>
    [o.project_title, o.concept_name, CITY[o.city] ?? o.city].some((v) =>
      v?.toLowerCase().includes(term),
    ),
  )

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-medium">Заказы</h1>
        <div className={s.filters}>
          <SearchField
            aria-label="Поиск по проекту, концепции или городу"
            placeholder="Проект, концепция, город"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <Select
            aria-label="Фильтр"
            className="w-48"
            value={status}
            onValueChange={setStatus}
            items={[
              { value: "", label: "Все статусы" },
              ...Object.entries(ORDER_STATUS).map(([value, label]) => ({ value, label })),
            ]}
          />
        </div>
      </div>
      {q.isPending ? (
        <LoadingState rows={3} />
      ) : q.isError ? (
        <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
      ) : !orders?.length ? (
        <EmptyState
          title="Заказов нет"
          text={
            term || status
              ? "Измените запрос или выберите другой статус."
              : "Заказ появится, когда клиент нажмёт «Создать проект»."
          }
        />
      ) : (
        <Records kind="orders" columns={["Проект и концепция", "Квартира", "Статус", "Действия"]}>
          {orders.map((o) => (
            <li key={o.id} data-order={o.id}>
              <ItemTitle description={o.concept_name}>{o.project_title}</ItemTitle>
              <ItemTitle description={fmtDate(o.created_at)}>
                {CITY[o.city] ?? o.city} · {o.total_area_m2.toLocaleString("ru-RU")} м²
              </ItemTitle>
              <Status value={o.status}>{ORDER_STATUS[o.status] ?? o.status}</Status>
              <div className={s.tools}>
                <Link href={`/admin/orders/${o.id}`} className={s.action}>
                  Проверка
                </Link>
                <a
                  href={`/api/v1/admin/orders/${o.id}/package`}
                  download
                  aria-label="Скачать JSON"
                  title="Скачать JSON"
                  className={s.icon}
                >
                  <Download size={17} aria-hidden />
                </a>
                {!ORDER_FINAL.includes(o.status) && (
                  <button
                    type="button"
                    className={s.cancel}
                    onClick={() => setConfirm(o.id)}
                    aria-label="Отменить заказ"
                    title="Отменить заказ"
                  >
                    <Ban size={17} aria-hidden />
                  </button>
                )}
              </div>
              {!ORDER_FINAL.includes(o.status) && confirm === o.id && (
                <div className={s.confirm}>
                  <span>Вернуть заказ будет нельзя</span>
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
                </div>
              )}
            </li>
          ))}
        </Records>
      )}
    </section>
  )
}
