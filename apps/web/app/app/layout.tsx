"use client"

import { usePathname, useRouter } from "next/navigation"
import { useEffect } from "react"

import { LoadingState } from "@/components/screen-states"
import { SiteHeader } from "@/components/site-header"
import { useMe } from "@/features/auth/model/hooks"

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const { data: me, isPending } = useMe()
  const router = useRouter()
  const pathname = usePathname()

  useEffect(() => {
    if (!isPending && me === null)
      router.replace(`/auth/login?next=${encodeURIComponent(pathname)}`)
  }, [isPending, me, pathname, router])

  return (
    <>
      <SiteHeader />
      <main className="mx-auto max-w-5xl px-4 py-8">
        {me ? children : <LoadingState rows={2} />}
      </main>
    </>
  )
}
