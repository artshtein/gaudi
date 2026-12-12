"use client"

import Link from "next/link"
import { useDeferredValue, useState } from "react"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { Input } from "@/components/ui/input"
import { fmtDate, useAdminUsers } from "@/features/admin/model/hooks"
import { errorMessage } from "@/lib/http"

const ROLE: Record<string, string> = { client: "клиент", operator: "оператор", admin: "админ" }

export default function AdminUsers() {
  const [q, setQ] = useState("")
  const users = useAdminUsers(useDeferredValue(q.trim()))

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-medium">Пользователи</h1>
        <Input
          type="search"
          aria-label="Поиск по email или имени"
          placeholder="Email или имя"
          className="w-64"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </div>
      {users.isPending ? (
        <LoadingState rows={3} />
      ) : users.isError ? (
        <ErrorState message={errorMessage(users.error)} onRetry={() => users.refetch()} />
      ) : users.data.length === 0 ? (
        <EmptyState
          title={q ? "Никого не нашли" : "Пользователей пока нет"}
          text={q ? "Проверьте email или имя." : "Они появятся после первой регистрации."}
        />
      ) : (
        <ul className="divide-y rounded-xl border">
          {users.data.map((u) => (
            <li
              key={u.id}
              data-user={u.email}
              className="flex flex-wrap items-center gap-3 p-3 text-sm"
            >
              <div className="min-w-0 flex-1">
                <p className="font-medium">
                  {u.name} · {u.email}
                </p>
                <p className="text-muted-foreground">
                  {ROLE[u.role] ?? u.role} · с {fmtDate(u.created_at)}
                </p>
              </div>
              {u.projects > 0 ? (
                <Link
                  href={`/admin/projects?user=${u.id}`}
                  className="underline underline-offset-2"
                >
                  Проекты: {u.projects}
                </Link>
              ) : (
                <span className="text-muted-foreground">Проектов нет</span>
              )}
            </li>
          ))}
        </ul>
      )}
      {users.data?.length === 100 && (
        <p className="text-sm text-muted-foreground">Показаны 100 последних. Уточните поиск.</p>
      )}
    </section>
  )
}
