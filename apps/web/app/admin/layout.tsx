"use client"

import {
  Building2,
  ChartNoAxesColumn,
  ClipboardList,
  FolderOpen,
  LogOut,
  Menu,
  Ruler,
  ScanLine,
  Users,
  X,
} from "lucide-react"
import Link from "next/link"
import { usePathname, useRouter } from "next/navigation"
import { useEffect, useRef, useState } from "react"

import { GaudiMark } from "@/components/gaudi-mark"
import { EmptyState, LoadingState } from "@/components/screen-states"
import { SiteHeader } from "@/components/site-header"
import { useLogout, useMe } from "@/features/auth/model/hooks"

import bronze from "../bronze.module.css"
import project from "../app/new/project.module.css"
import "../gaudi-fonts.css"
import s from "./admin.module.css"

const NAV = [
  [
    "Работа",
    [
      ["/admin/orders", "Заказы", ClipboardList],
      ["/admin/plans", "Планы", ScanLine],
      ["/admin/measurers", "Обмерщики", Ruler],
    ],
  ],
  [
    "База",
    [
      ["/admin/projects", "Проекты", FolderOpen],
      ["/admin/users", "Пользователи", Users],
      ["/admin/templates", "Шаблоны ЖК", Building2],
    ],
  ],
  ["Аналитика", [["/admin/funnel", "Воронка", ChartNoAxesColumn]]],
] as const

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const { data: me, isPending } = useMe()
  const router = useRouter()
  const pathname = usePathname()
  const staff = me?.role === "operator" || me?.role === "admin"
  const logout = useLogout()
  const [expanded, setExpanded] = useState(false)
  const toggle = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!isPending && me === null)
      router.replace(`/auth/login?next=${encodeURIComponent(pathname)}`)
  }, [isPending, me, pathname, router])

  if (!staff || !me)
    return (
      <div className={project.screen}>
        {me && <SiteHeader project />}
        <main className={project.planMain} aria-busy={isPending}>
          {!me ? (
            <LoadingState rows={2} />
          ) : (
            <div className="text-sm [--muted-foreground:var(--muted)]">
              <EmptyState title="Нет доступа" text="Этот раздел только для команды gAudI." />
            </div>
          )}
        </main>
      </div>
    )

  return (
    <div className={bronze.admin}>
      <div className={s.shell}>
        <header
          className={s.sidebar}
          onKeyDown={(e) => {
            if (e.key === "Escape" && expanded) {
              setExpanded(false)
              toggle.current?.focus()
            }
          }}
        >
          <div className={s.top}>
            <Link
              className={s.brand}
              href="/admin/plans"
              onClick={() => setExpanded(false)}
              aria-label="Gaudi, очередь планов"
            >
              <GaudiMark />
            </Link>
            <button
              type="button"
              className={s.toggle}
              aria-controls="admin-menu"
              aria-expanded={expanded}
              ref={toggle}
              onClick={() => setExpanded(!expanded)}
            >
              {expanded ? <X size={20} /> : <Menu size={20} />} Меню
            </button>
          </div>
          <div className={s.menu} id="admin-menu" data-open={expanded}>
            <nav aria-label="Админка">
              {NAV.map(([group, items]) => (
                <div key={group} className={s.group}>
                  <p>{group}</p>
                  {items.map(([href, label, Icon]) => (
                    <Link
                      key={href}
                      href={href}
                      onClick={() => setExpanded(false)}
                      aria-current={
                        pathname === href || pathname.startsWith(href + "/") ? "page" : undefined
                      }
                    >
                      <Icon size={19} aria-hidden strokeWidth={1.65} />
                      {label}
                    </Link>
                  ))}
                </div>
              ))}
            </nav>
            <div className={s.account}>
              <Link href="/app">Мои проекты</Link>
              <div>
                <span className={s.avatar} aria-hidden>
                  {me.name.slice(0, 1)}
                </span>
                <div className="min-w-0">
                  <p className="truncate">{me.name}</p>
                  <small>{me.role === "admin" ? "Администратор" : "Оператор"}</small>
                </div>
                <button
                  type="button"
                  aria-label="Выйти"
                  title="Выйти"
                  disabled={logout.isPending}
                  onClick={() => logout.mutate(undefined, { onSettled: () => router.push("/") })}
                >
                  <LogOut size={18} />
                </button>
              </div>
            </div>
          </div>
        </header>
        <main className={s.main}>{children}</main>
      </div>
    </div>
  )
}
