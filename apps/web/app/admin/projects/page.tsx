"use client"

import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { Suspense, useDeferredValue, useState } from "react"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { Input } from "@/components/ui/input"
import { NativeSelect } from "@/components/ui/native-select"
import { CITY, PROJECT_STATUS, fmtDate, useAdminProjects } from "@/features/admin/model/hooks"
import { errorMessage } from "@/lib/http"

function Projects() {
  const router = useRouter()
  const user = useSearchParams().get("user") ?? ""
  const [q, setQ] = useState("")
  const [status, setStatus] = useState("")
  const list = useAdminProjects({ q: useDeferredValue(q.trim()), status, user })

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-medium">Проекты</h1>
        <div className="flex flex-wrap gap-2">
          <Input
            type="search"
            aria-label="Поиск по названию, адресу или email"
            placeholder="Название, адрес, email"
            className="w-64"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <NativeSelect
            aria-label="Статус"
            className="w-56"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
          >
            <option value="">Все статусы</option>
            {Object.entries(PROJECT_STATUS).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </NativeSelect>
        </div>
      </div>
      {user && (
        <p className="text-sm">
          Проекты одного пользователя.{" "}
          <button
            type="button"
            className="underline underline-offset-2"
            onClick={() => router.replace("/admin/projects")}
          >
            Показать все
          </button>
        </p>
      )}
      {list.isPending ? (
        <LoadingState rows={3} />
      ) : list.isError ? (
        <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} />
      ) : list.data.length === 0 ? (
        <EmptyState
          title="Проектов не нашли"
          text={
            q || status
              ? "Измените поиск или статус."
              : "Проекты появятся после регистрации клиентов."
          }
        />
      ) : (
        <ul className="divide-y rounded-xl border">
          {list.data.map((p) => (
            <li
              key={p.id}
              data-project={p.id}
              className="flex flex-wrap items-center gap-3 p-3 text-sm"
            >
              <div className="min-w-0 flex-1">
                <Link
                  href={`/admin/projects/${p.id}`}
                  className="font-medium underline-offset-2 hover:underline"
                >
                  {p.title}
                </Link>
                <p className="text-muted-foreground">
                  {p.owner_email} · {CITY[p.city] ?? p.city} · {fmtDate(p.updated_at)}
                  {p.archived && " · в архиве"}
                </p>
              </div>
              <span className="w-56 text-right" data-status={p.status}>
                {p.status_label}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export default function AdminProjects() {
  return (
    <Suspense>
      <Projects />
    </Suspense>
  )
}
