"use client"

import Link from "next/link"
import { usePathname, useRouter } from "next/navigation"
import { useEffect } from "react"

import { EmptyState, LoadingState } from "@/components/screen-states"
import { SiteHeader } from "@/components/site-header"
import { useMe } from "@/features/auth/model/hooks"
import { cn } from "@/lib/utils"

const NAV = [
  ["/admin/plans", "Планы"],
  ["/admin/templates", "Шаблоны ЖК"],
  ["/admin/orders", "Заказы"],
  ["/admin/measurers", "Обмерщики"],
  ["/admin/projects", "Проекты"],
  ["/admin/users", "Пользователи"],
  ["/admin/funnel", "Воронка"],
] as const

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const { data: me, isPending } = useMe()
  const router = useRouter()
  const pathname = usePathname()
  const staff = me?.role === "operator" || me?.role === "admin"

  useEffect(() => {
    if (!isPending && me === null)
      router.replace(`/auth/login?next=${encodeURIComponent(pathname)}`)
  }, [isPending, me, pathname, router])

  return (
    <>
      <SiteHeader />
      <main className="mx-auto max-w-5xl px-4 py-6">
        {!me ? (
          <LoadingState rows={2} />
        ) : !staff ? (
          <EmptyState title="Нет доступа" text="Этот раздел только для команды gAudI." />
        ) : (
          <div className="space-y-6">
            <nav className="flex flex-wrap gap-2" aria-label="Админка">
              {NAV.map(([href, label]) => (
                <Link
                  key={href}
                  href={href}
                  className={cn(
                    "rounded-full border px-3 py-1 text-sm",
                    pathname.startsWith(href) ? "border-foreground" : "text-muted-foreground",
                  )}
                >
                  {label}
                </Link>
              ))}
            </nav>
            {children}
          </div>
        )}
      </main>
    </>
  )
}
