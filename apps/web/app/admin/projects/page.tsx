"use client"

import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { Suspense, useDeferredValue, useState } from "react"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { Select } from "@/components/ui/select"
import { CITY, PROJECT_STATUS, fmtDate, useAdminProjects } from "@/features/admin/model/hooks"
import { errorMessage } from "@/lib/http"

import s from "../admin.module.css"
import { ItemTitle, Records, SearchField, Status } from "../records"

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
        <div className={s.filters}>
          <SearchField
            aria-label="Поиск по названию, адресу или email"
            placeholder="Название, адрес, email"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <Select
            aria-label="Статус"
            className="w-56"
            value={status}
            onValueChange={setStatus}
            items={[
              { value: "", label: "Все статусы" },
              ...Object.entries(PROJECT_STATUS).map(([value, label]) => ({ value, label })),
            ]}
          />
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
        <Records kind="projects" columns={["Проект", "Владелец", "Обновлён", "Статус"]}>
          {list.data.map((p) => (
            <li key={p.id} data-project={p.id}>
              <ItemTitle
                description={
                  <>
                    {CITY[p.city] ?? p.city}
                    {p.archived && " · в архиве"}
                  </>
                }
              >
                <Link href={`/admin/projects/${p.id}`} className={s.detailLink}>
                  {p.title}
                </Link>
              </ItemTitle>
              <span>{p.owner_email}</span>
              <span className="text-muted-foreground">{fmtDate(p.updated_at)}</span>
              <Status value={p.status}>{p.status_label}</Status>
            </li>
          ))}
        </Records>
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
