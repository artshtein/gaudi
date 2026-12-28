"use client"

import Image from "next/image"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { Suspense, useEffect, useRef } from "react"

import { GaudiMark } from "@/components/gaudi-mark"
import { SiteHeader } from "@/components/site-header"
import { afterLoginHref, useMe } from "@/features/auth/model/hooks"

import { playPendant } from "../(marketing)/pendant"
import "../gaudi-fonts.css"
import s from "./auth.module.css"
import { LoginForm } from "./login/login-form"
import { RegistrationForm } from "./register/registration-form"

export type AuthMode = "login" | "register"

function AuthBackdrop({ active }: { active: boolean }) {
  const image = useRef<HTMLImageElement>(null)
  const layer = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const room = image.current
    const canvas = layer.current
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)")
    if (!active || !room || !canvas || reduce.matches) return

    let stopped = false
    let cancel: (() => void) | undefined
    const stop = () => {
      stopped = true
      cancel?.()
      canvas.hidden = true
    }
    const background = new window.Image()
    background.src = "/landing/unlit.webp"
    Promise.all([room.decode(), background.decode()])
      .then(() => {
        if (stopped) return
        const ctx = canvas.getContext("2d")
        if (!ctx) return
        canvas.width = room.naturalWidth
        canvas.height = room.naturalHeight
        ctx.drawImage(room, 0, 0)
        cancel = playPendant(ctx, room, background)
        canvas.hidden = false
      })
      // При ошибке загрузки остаётся исходная фотография.
      .catch(stop)
    reduce.addEventListener("change", stop)
    return () => {
      reduce.removeEventListener("change", stop)
      stop()
    }
  }, [active])

  return (
    <div className={s.backdrop} aria-hidden="true">
      <Image ref={image} src="/landing/room.webp" alt="" fill priority unoptimized />
      <canvas ref={layer} hidden />
    </div>
  )
}

/** Вошедшему на странице входа делать нечего, ведём к проектам. Смотрим только на первый ответ:
 * после регистрации здесь же клиент идёт на экран знакомства, и мешать этому нельзя. */
function useSkipIfSignedIn(standalone: boolean) {
  const { data: me } = useMe()
  const router = useRouter()
  const known = useRef(false)
  useEffect(() => {
    if (!standalone || known.current || me === undefined) return
    known.current = true
    if (me) router.replace(afterLoginHref([], new URLSearchParams(location.search).get("next")))
  }, [me, router, standalone])
}

export function AuthScreen({
  mode,
  scene,
  active,
}: {
  mode: AuthMode
  scene?: React.RefObject<HTMLDivElement | null>
  active?: boolean
}) {
  useSkipIfSignedIn(!scene)
  return (
    <div
      className={s.page}
      ref={scene}
      data-active={active}
      inert={active === false}
      tabIndex={scene ? -1 : undefined}
    >
      <AuthBackdrop active={active !== false} />
      <SiteHeader
        guestHeader={
          <header className={s.header}>
            <Link
              className={s.brand}
              href="/"
              onNavigate={
                scene
                  ? (event) => {
                      event.preventDefault()
                      window.history.back()
                    }
                  : undefined
              }
              aria-label="Gaudi, на главную"
            >
              <GaudiMark />
            </Link>
            {mode === "register" && (
              <div className={s.login}>
                <span>Уже есть аккаунт?</span> <Link href="/auth/login">Войти</Link>
              </div>
            )}
          </header>
        }
      />
      <main className={s.main}>
        {mode === "login" ? (
          <Suspense>
            <LoginForm />
          </Suspense>
        ) : (
          <RegistrationForm />
        )}
      </main>
    </div>
  )
}
