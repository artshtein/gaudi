"use client"

import { usePathname, useRouter } from "next/navigation"
import { useEffect } from "react"

import { ErrorState, LoadingState } from "@/components/screen-states"
import { SiteHeader } from "@/components/site-header"
import { useMe } from "@/features/auth/model/hooks"
import { useProjects } from "@/features/projects/model/hooks"
import { errorMessage } from "@/lib/http"

import "../gaudi-fonts.css"
import s from "./new/project.module.css"

function NewProjectHeader() {
  const { data } = useProjects()
  return <SiteHeader project firstProject={!data?.length} />
}

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const { data: me, isPending, isError, error, refetch } = useMe()
  const router = useRouter()
  const pathname = usePathname()

  useEffect(() => {
    if (!isPending && me === null)
      router.replace(`/auth/login?next=${encodeURIComponent(pathname)}`)
  }, [isPending, me, pathname, router])

  const starting = pathname === "/app/new" || pathname === "/app/welcome"
  const library = pathname === "/app"
  const immersive = /\/(concepts|finish|order)$/.test(pathname)
  const projectScreen =
    /^\/app\/p\/[^/]+(?:\/(?:brief|tz|3d|concepts|finish|order|plan(?:\/(?:upload|templates|no-plan|processing|review))?))?$/.test(
      pathname,
    )
  // без связи профиль не пришёл: раньше здесь оставалась вечная загрузка
  const content = me ? (
    children
  ) : isError ? (
    <ErrorState message={errorMessage(error)} onRetry={() => refetch()} />
  ) : (
    <LoadingState rows={2} />
  )
  if (library || starting || projectScreen) {
    return (
      <div className={s.screen}>
        {me &&
          !immersive &&
          (starting ? <NewProjectHeader /> : <SiteHeader project library={library} />)}
        <main className={projectScreen || library ? s.planMain : s.main} aria-busy={isPending}>
          {content}
        </main>
      </div>
    )
  }

  return (
    <>
      <SiteHeader />
      <main className="mx-auto max-w-5xl px-4 py-8">{content}</main>
    </>
  )
}
