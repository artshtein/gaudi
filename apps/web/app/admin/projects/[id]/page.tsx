"use client"

import Link from "next/link"
import { use } from "react"

import { ErrorState, LoadingState } from "@/components/screen-states"
import { CITY, ORDER_STATUS, fmtDate, useAdminProject } from "@/features/admin/model/hooks"
import { errorMessage } from "@/lib/http"

// подписи серверных и клиентских событий воронки (apps/api/app/domain/events.py)
const EVENT: Record<string, string> = {
  project_created: "Проект создан",
  plan_method_selected: "Выбран способ плана",
  plan_uploaded: "План загружен",
  recognition_done: "Распознавание закончено",
  operator_plan_done: "Инженер подготовил план",
  plan_confirmed: "План подтверждён",
  brief_completed: "Анкета заполнена",
  tz_confirmed: "ТЗ подтверждено",
  concepts_more: "Попросил ещё концепции",
  concept_selected: "Концепция выбрана",
  order_created: "Заказ создан",
}

export default function AdminProject({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const q = useAdminProject(id)

  if (q.isPending) return <LoadingState rows={4} />
  if (q.isError) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
  const p = q.data

  return (
    <article className="space-y-6">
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

      <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[10rem_1fr]">
        <dt className="text-muted-foreground">Статус</dt>
        <dd data-status={p.status}>
          {p.status_label} (шаг «{p.step}»){p.archived && ", в архиве"}
        </dd>
        <dt className="text-muted-foreground">Создан</dt>
        <dd>{fmtDate(p.created_at)}</dd>
        <dt className="text-muted-foreground">Концепция</dt>
        <dd>{p.concept ?? "не выбрана"}</dd>
        <dt className="text-muted-foreground">Заказ</dt>
        <dd>
          {p.order ? (
            <Link href={`/admin/orders/${p.order.id}`} className="underline underline-offset-2">
              {ORDER_STATUS[p.order.status] ?? p.order.status}
            </Link>
          ) : (
            "нет"
          )}
        </dd>
      </dl>

      <section className="space-y-3">
        <h2 className="font-medium">
          Анкета
          {p.brief && (
            <span className="font-normal text-muted-foreground">
              {" "}
              · ответов {p.brief.answered} из {p.brief.total}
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
            <div key={b.title} className="rounded-xl border p-3">
              <h3 className="mb-2 text-sm font-medium">{b.title}</h3>
              <dl className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
                {b.items.map((i) => (
                  <div key={i.question} className="contents">
                    <dt className="text-muted-foreground">{i.question}</dt>
                    <dd className="break-words">{i.answer}</dd>
                  </div>
                ))}
              </dl>
            </div>
          ))
        )}
      </section>

      <section className="space-y-2">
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
