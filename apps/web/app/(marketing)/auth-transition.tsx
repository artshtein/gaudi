"use client"

import { useEffect, useRef, useState } from "react"

import { AuthScreen, type AuthMode } from "../auth/auth-screen"

export function AuthTransition({ mode }: { mode: AuthMode | null }) {
  const active = mode !== null
  const scene = useRef<HTMLDivElement>(null)
  // Оставляем форму в кадре до конца обратной анимации.
  const [present, setPresent] = useState(mode)
  if (mode && mode !== present) setPresent(mode)

  useEffect(() => {
    const screen = scene.current
    if (!screen) return
    if (active) {
      screen.focus({ preventScroll: true })
      const onKey = (event: KeyboardEvent) => {
        if (event.key === "Escape" && !event.defaultPrevented) window.history.back()
      }
      window.addEventListener("keydown", onKey)
      return () => window.removeEventListener("keydown", onKey)
    }

    let cancelled = false
    const animations = screen.getAnimations().map((animation) => animation.finished)
    Promise.allSettled(animations).then(() => {
      if (!cancelled) setPresent(null)
    })
    return () => {
      cancelled = true
    }
  }, [active])

  if (!present) return null
  return <AuthScreen mode={present} scene={scene} active={active} />
}
