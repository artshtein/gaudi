"use client"

import { useRouter } from "next/navigation"
import { useEffect, useState } from "react"

import { LoadingState } from "@/components/screen-states"
import { useMe } from "@/features/auth/model/hooks"
import { Welcome } from "@/features/welcome/components/welcome"
import { finishWelcome, welcomePending } from "@/features/welcome/model/once"

export default function WelcomePage() {
  const router = useRouter()
  const { data: me } = useMe()
  // app/layout показывает страницу только вошедшему, поэтому me здесь уже есть
  const [pending] = useState(() => welcomePending(me?.id))

  useEffect(() => {
    if (!pending) router.replace("/app")
  }, [pending, router])

  if (!pending) return <LoadingState rows={2} />
  return (
    <Welcome
      onDone={() => {
        finishWelcome()
        router.replace("/app/new")
      }}
    />
  )
}
