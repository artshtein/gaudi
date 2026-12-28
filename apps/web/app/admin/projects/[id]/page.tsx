"use client"

import { Copy } from "lucide-react"
import Link from "next/link"
import { use } from "react"
import { toast } from "sonner"

import { ErrorState, LoadingState } from "@/components/screen-states"
import { CITY, ORDER_STATUS, fmtDate, useAdminProject } from "@/features/admin/model/hooks"
import { errorMessage } from "@/lib/http"

import s from "../../admin.module.css"
import { Status } from "../../records"
import { Photos } from "./photos"

// подписи серверных и клиентских событий воронки (apps/api/app/domain/events.py)
const EVENT: Record<string, string> = {
  project_created: "Проект создан",
  plan_method_selected: "Выбран способ плана",
  plan_uploaded: "План загружен",
  recognition_done: "Распознавание закончено",
  plan_recognized: "План распознан",
  operator_plan_done: "Инженер подготовил план",
  plan_edit_action: "Правка плана",
  plan_confirmed: "План подтверждён",
  brief_block_started: "Открыт раздел анкеты",
  brief_block_done: "Пройден раздел анкеты",
  brief_abandoned: "Вышел из анкеты",
  brief_completed: "Анкета заполнена",
  conflict_shown: "Показано, что не сходится",
  conflict_resolved: "Выбрано решение",
  tz_confirmed: "ТЗ подтверждено",
  concepts_shown: "Показаны концепции",
  concepts_more: "Попросил ещё концепции",
  concept_selected: "Концепция выбрана",
  order_created: "Заказ создан",
  design_delivered: "Проект выдан клиенту",
}

export default function AdminProject({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const q = useAdminProject(id)

  if (q.isPending) return <LoadingState rows={4} />
  if (q.isError) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
  const p = q.data

  return (
    <article className={s.project}>
      <header className="space-y-1">
        <Link
          href="/admin/projects"
          className="text-sm text-muted-foreground underline-offset-2 hover:underline"
        >
          ← Проекты
        </Link>
        <h1 className="text-xl font-medium">{p.title}</h1>
        <p className="text-sm text-muted-foreground">
          {p.owner.name} · {p.owner.email} · {CITY[p.city] ?? p.city}
          {p.address && ` · ${p.address}`}
        </p>
      </header>

      <dl className={s.facts}>
        <dt>ID проекта</dt>
        <dd className={s.identifier}>
          <code>{id}</code>
          <button
            type="button"
            className={s.icon}
            aria-label="Скопировать ID проекта"
            title="Скопировать ID проекта"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(id)
                toast.success("ID проекта скопирован")
              } catch {
                toast.error("Скопируйте ID проекта вручную")
              }
            }}
          >
            <Copy size={15} />
          </button>
        </dd>
        <dt className="text-muted-foreground">{p.order ? "Этап" : "Статус"}</dt>
        <dd>
          {!p.order && <Status value={p.status}>{p.status_label}</Status>} Шаг «{p.step}»
          {p.archived && ", в архиве"}
        </dd>
        <dt className="text-muted-foreground">Создан</dt>
        <dd>{fmtDate(p.created_at)}</dd>
        <dt className="text-muted-foreground">Концепция</dt>
        <dd>{p.concept ?? "не выбрана"}</dd>
        <dt className="text-muted-foreground">Заказ</dt>
        <dd>
          {p.order ? (
            <Link href={`/admin/orders/${p.order.id}`} className="underline underline-offset-2">
              <Status value={p.order.status}>
                {ORDER_STATUS[p.order.status] ?? p.order.status}
              </Status>
            </Link>
          ) : (
            "нет"
          )}
        </dd>
      </dl>

      <section className={s.answers}>
        <h2 className="font-medium">
          Анкета
          {p.brief && (
            <span className="font-normal text-muted-foreground">
              {" "}
              Ответов {p.brief.answered} из {p.brief.total}
              {p.brief.completed_at
                ? `, заполнена ${fmtDate(p.brief.completed_at)}`
                : ", не закончена"}
            </span>
          )}
        </h2>
        {!p.brief || p.brief.blocks.length === 0 ? (
          <p className="text-sm text-muted-foreground">Клиент ещё не отвечал.</p>
        ) : (
          p.brief.blocks.map((b) => (
            <div key={b.title} className={s.block}>
              <h3 className="mb-2 text-sm font-medium">{b.title}</h3>
              <dl className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
                {b.items.map((i) => (
                  <div key={i.question} className="contents">
                    <dt className="text-muted-foreground">{i.question}</dt>
                    <dd className="break-words">
                      {i.answer}
                      {i.photos.length > 0 && <Photos items={i.photos} />}
                    </dd>
                  </div>
                ))}
              </dl>
            </div>
          ))
        )}
      </section>

      <section className={s.events}>
        <h2 className="font-medium">События</h2>
        {p.events.length === 0 ? (
          <p className="text-sm text-muted-foreground">Событий нет.</p>
        ) : (
          <ol className="space-y-1 text-sm">
            {p.events.map((e, n) => (
              <li key={n} data-event={e.name} className="flex gap-3">
                <span className="w-32 shrink-0 text-muted-foreground">{fmtDate(e.ts)}</span>
                <span>{EVENT[e.name] ?? e.name}</span>
              </li>
            ))}
          </ol>
        )}
      </section>
    </article>
  )
}
