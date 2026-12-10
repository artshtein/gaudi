"use client"

import { useSearchParams } from "next/navigation"

export type ScreenState = "loading" | "empty" | "error" | "success"

/** В dev-режиме ?state=loading|empty|error|success показывает нужное состояние экрана (для вёрстки). */
export function useForcedState(): ScreenState | null {
  const params = useSearchParams()
  if (process.env.NODE_ENV === "production") return null
  const s = params.get("state")
  return s === "loading" || s === "empty" || s === "error" || s === "success" ? s : null
}
