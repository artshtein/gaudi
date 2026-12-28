"use client"

import { Collapsible } from "@base-ui/react/collapsible"
import { ChevronDown } from "lucide-react"
import Link from "next/link"
import { useDeferredValue, useState } from "react"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { CITY, fmtDate, useAdminProjects, useAdminUsers } from "@/features/admin/model/hooks"
import { errorMessage } from "@/lib/http"

import s from "../admin.module.css"
import { ItemTitle, Records, SearchField, Status } from "../records"
import styles from "./users.module.css"

const ROLE: Record<string, string> = { client: "клиент", operator: "оператор", admin: "админ" }

function UserProjects({ user, count }: { user: string; count: number }) {
  const projects = useAdminProjects({ user, q: "", status: "" })
  if (projects.isPending) return <LoadingState rows={Math.min(count, 4)} />
  if (projects.isError)
    return <ErrorState message={errorMessage(projects.error)} onRetry={() => projects.refetch()} />
  if (!projects.data.length) return <p>Проектов нет</p>

  return (
    <>
      <ul className={styles.projects} aria-label="Проекты пользователя">
        {projects.data.map((p) => (
          <li key={p.id} data-project={p.id}>
            <Link href={`/admin/projects/${p.id}`} className={styles.project}>
              <ItemTitle description={CITY[p.city] ?? p.city}>
                {p.title}
                {p.archived && " · в архиве"}
              </ItemTitle>
              <Status value={p.status}>{p.status_label}</Status>
              <time dateTime={p.updated_at}>{fmtDate(p.updated_at)}</time>
            </Link>
          </li>
        ))}
      </ul>
      {count > projects.data.length && (
        <p className="mt-3 text-sm text-muted-foreground">
          Показаны последние {projects.data.length} из {count} проектов
        </p>
      )}
      <Link href={`/admin/projects?user=${user}`} className={styles.search}>
        Поиск по проектам пользователя
      </Link>
    </>
  )
}

export default function AdminUsers() {
  const [q, setQ] = useState("")
  const users = useAdminUsers(useDeferredValue(q.trim()))

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-medium">Пользователи</h1>
        <SearchField
          aria-label="Поиск по email или имени"
          placeholder="Email или имя"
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
        <Records kind="users" columns={["Пользователь", "Роль", "Регистрация", "Проекты"]}>
          {users.data.map((u) => (
            <Collapsible.Root key={u.id} render={<li data-user={u.email} />}>
              <div className={s.person}>
                <span aria-hidden className={s.avatar}>
                  {u.name.slice(0, 1)}
                </span>
                <ItemTitle description={u.email}>{u.name}</ItemTitle>
              </div>
              <Status value={u.role}>{ROLE[u.role] ?? u.role}</Status>
              <span className="text-muted-foreground">{fmtDate(u.created_at)}</span>
              {u.projects > 0 ? (
                <>
                  <Collapsible.Trigger className={`${s.action} ${styles.toggle}`}>
                    Проекты: {u.projects}
                    <ChevronDown size={16} aria-hidden />
                  </Collapsible.Trigger>
                  <Collapsible.Panel className={styles.panel}>
                    <div className={styles.clip}>
                      <div className={styles.body}>
                        <UserProjects user={u.id} count={u.projects} />
                      </div>
                    </div>
                  </Collapsible.Panel>
                </>
              ) : (
                <span className="text-muted-foreground">Проектов нет</span>
              )}
            </Collapsible.Root>
          ))}
        </Records>
      )}
      {users.data?.length === 100 && (
        <p className="text-sm text-muted-foreground">Показаны 100 последних. Уточните поиск.</p>
      )}
    </section>
  )
}
