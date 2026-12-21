"use client"

import { ArrowLeft } from "lucide-react"
import Link from "next/link"
import { usePathname, useRouter } from "next/navigation"
import { createContext, useContext, useLayoutEffect, useRef, useState, type ReactNode } from "react"
import { createPortal } from "react-dom"

import { StepNavigation } from "@/components/step-navigation"
import "./transitions.css"

const PlanNavigation = createContext<((href: string) => void) | null>(null)

const NextSlot = createContext<HTMLDivElement | null>(null)

// Сохраняем одну панель и шкалу при переходах между способами загрузки.
export function PlanNext({ children }: { children: ReactNode }) {
  const target = useContext(NextSlot)
  return target && createPortal(children, target)
}

export function PlanNavigationProvider({
  projectId,
  children,
}: {
  projectId: string
  children: ReactNode
}) {
  const [target, setTarget] = useState<HTMLDivElement | null>(null)
  const pathname = usePathname()
  const router = useRouter()
  const committed = useRef<(() => void) | null>(null)

  useLayoutEffect(() => {
    committed.current?.()
    committed.current = null
  }, [pathname])

  function navigate(href: string) {
    // Next сохраняет общий каркас. Снимки нужны только для смены содержимого двух колонок.
    const transition = document.startViewTransition(
      () =>
        new Promise<void>((resolve) => {
          // При медленном ответе снимаем блокировку отрисовки, не отменяя переход.
          const limit = window.setTimeout(resolve, 650)
          committed.current = () => {
            window.clearTimeout(limit)
            resolve()
          }
          router.push(href, { scroll: false })
        }),
    )
    void transition.ready.catch(() => {}) // Браузер может пропустить эффект при повторном клике.
  }

  const methods = `/app/p/${projectId}/plan`
  return (
    <PlanNavigation.Provider value={navigate}>
      <NextSlot.Provider value={target}>{children}</NextSlot.Provider>
      <StepNavigation
        current={1}
        back={
          pathname === methods ? (
            <Link href="/app">
              <ArrowLeft size={17} aria-hidden />
              Назад
            </Link>
          ) : (
            <PlanLink href={methods} aria-label="Назад · Другой способ">
              <ArrowLeft size={17} aria-hidden />
              Назад
            </PlanLink>
          )
        }
        next={<div ref={setTarget} />}
      />
    </PlanNavigation.Provider>
  )
}

export function PlanLink({
  href,
  ...props
}: Omit<React.ComponentProps<typeof Link>, "href" | "onNavigate"> & { href: string }) {
  const navigate = useContext(PlanNavigation)
  return (
    <Link
      {...props}
      href={href}
      scroll={false}
      onNavigate={(event) => {
        if (
          !navigate ||
          !document.startViewTransition ||
          window.matchMedia("(prefers-reduced-motion: reduce)").matches
        )
          return
        event.preventDefault()
        navigate(href)
      }}
    />
  )
}
