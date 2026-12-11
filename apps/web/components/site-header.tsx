"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"

import { Button } from "@/components/ui/button"
import { useLogout, useMe } from "@/features/auth/model/hooks"

export function SiteHeader() {
  const { data: me } = useMe()
  const logout = useLogout()
  const router = useRouter()
  return (
    <header className="border-b">
      <div className="mx-auto flex h-14 max-w-5xl items-center justify-between px-4">
        <Link href={me ? "/app" : "/"} className="font-semibold">
          gAudI
        </Link>
        {me ? (
          <div className="flex items-center gap-3 text-sm">
            {(me.role === "operator" || me.role === "admin") && (
              <Link href="/admin/plans" className="underline underline-offset-2">
                Админка
              </Link>
            )}
            <span className="hidden text-muted-foreground sm:inline">{me.name}</span>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => logout.mutate(undefined, { onSettled: () => router.push("/") })}
            >
              Выйти
            </Button>
          </div>
        ) : (
          <nav className="flex gap-2">
            <Button variant="ghost" size="sm" render={<Link href="/auth/login" />}>
              Войти
            </Button>
            <Button size="sm" render={<Link href="/auth/register" />}>
              Создать проект
            </Button>
          </nav>
        )}
      </div>
    </header>
  )
}
