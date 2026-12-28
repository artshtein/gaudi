"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"

import { GaudiMark } from "@/components/gaudi-mark"
import { Button, buttonVariants } from "@/components/ui/button"
import { useLogout, useMe } from "@/features/auth/model/hooks"

export function SiteHeader({
  guestHeader,
  project,
  library,
  firstProject,
}: {
  guestHeader?: React.ReactNode
  project?: boolean
  library?: boolean
  firstProject?: boolean
}) {
  const { data: me } = useMe()
  const logout = useLogout()
  const router = useRouter()
  if (!me && guestHeader) return guestHeader
  if (project && me)
    return (
      <header>
        <Link
          href={firstProject ? "/" : "/app"}
          aria-label={firstProject ? "Gaudi, на главную" : "Gaudi, мои проекты"}
        >
          <GaudiMark />
        </Link>
        <nav>
          {(me.role === "operator" || me.role === "admin") && (
            <Link href="/admin/plans">Админка</Link>
          )}
          {library || firstProject ? (
            <span className="hidden max-w-[25vw] truncate sm:block">{me.name}</span>
          ) : (
            <Link href="/app">Мои проекты</Link>
          )}
          <button onClick={() => logout.mutate(undefined, { onSettled: () => router.push("/") })}>
            Выйти
          </button>
        </nav>
      </header>
    )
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
            <Link href="/auth/login" className={buttonVariants({ variant: "ghost", size: "sm" })}>
              Войти
            </Link>
            <Link href="/auth/register" className={buttonVariants({ size: "sm" })}>
              Создать проект
            </Link>
          </nav>
        )}
      </div>
    </header>
  )
}
