"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { use, useEffect } from "react"

import { ErrorState, LoadingState } from "@/components/screen-states"
import { Button } from "@/components/ui/button"
import { useMe } from "@/features/auth/model/hooks"
import { useOrder } from "@/features/order/model/hooks"
import { ApiError, errorMessage } from "@/lib/http"

export default function OrderPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const q = useOrder(id)
  const { data: me } = useMe()
  const missing = q.error instanceof ApiError && q.error.status === 404

  useEffect(() => {
    if (missing) router.replace(`/app/p/${id}/finish`)
  }, [missing, id, router])

  if (q.isPending || missing) return <LoadingState rows={2} />
  if (q.isError) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
  const created = new Date(q.data.created_at).toLocaleString("ru-RU", {
    dateStyle: "long",
    timeStyle: "short",
  })

  return (
    <section className="max-w-xl space-y-4">
      <h2 className="text-xl font-medium">Команда готовит ваш проект</h2>
      <p>
        Мы напишем на {me?.email ? <b>{me.email}</b> : "вашу почту"}, когда проект будет готов.
        Ничего делать не нужно, страницу можно закрыть.
      </p>
      <p className="text-sm text-muted-foreground">Заказ принят {created}.</p>
      <Button variant="outline" render={<Link href="/app" />}>
        К моим проектам
      </Button>
    </section>
  )
}
