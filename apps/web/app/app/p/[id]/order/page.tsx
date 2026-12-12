"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { use, useEffect } from "react"

import { ErrorState, LoadingState } from "@/components/screen-states"
import { buttonVariants } from "@/components/ui/button"
import { useOrder } from "@/features/order/model/hooks"
import { ApiError, errorMessage } from "@/lib/http"

export default function OrderPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const q = useOrder(id)
  const missing = q.error instanceof ApiError && q.error.status === 404

  useEffect(() => {
    if (missing) router.replace(`/app/p/${id}/finish`)
  }, [missing, id, router])

  if (q.isPending || missing) return <LoadingState rows={2} />
  if (q.isError) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
  const fmt = (s: string) =>
    new Date(s).toLocaleString("ru-RU", { dateStyle: "long", timeStyle: "short" })
  const created = fmt(q.data.created_at)

  if (q.data.stage === "delivered")
    return (
      <section className="max-w-xl space-y-4">
        <h2 className="text-xl font-medium">Проект готов</h2>
        <p>
          Дизайн-проект вашей квартиры: планы, свет, розетки, отделка и мебель. PDF удобнее смотреть
          на компьютере.
        </p>
        {q.data.pdf_url ? (
          <a href={q.data.pdf_url} download className={buttonVariants()}>
            Скачать проект (PDF)
          </a>
        ) : (
          <p className="text-sm text-muted-foreground">
            Файл проекта пока не прикреплён. Он появится здесь, как только мы его загрузим.
          </p>
        )}
        <p className="text-sm text-muted-foreground">
          Заказ принят {created}
          {q.data.delivered_at && <>, проект готов {fmt(q.data.delivered_at)}</>}.
        </p>
        <Link href="/app" className={buttonVariants({ variant: "outline" })}>
          К моим проектам
        </Link>
      </section>
    )

  if (q.data.stage === "cancelled")
    return (
      <section className="max-w-xl space-y-4">
        <h2 className="text-xl font-medium">Заказ отменён</h2>
        <p>Проект по этому заказу делать не будем. Чтобы заказать снова, создайте новый проект.</p>
        <p className="text-sm text-muted-foreground">Заказ принят {created}.</p>
        <Link href="/app" className={buttonVariants({ variant: "outline" })}>
          К моим проектам
        </Link>
      </section>
    )

  return (
    <section className="max-w-xl space-y-4">
      <h2 className="text-xl font-medium">Команда готовит ваш проект</h2>
      <p>
        Когда проект будет готов, он появится на этой странице. Ничего делать не нужно, страницу
        можно закрыть.
      </p>
      <p className="text-sm text-muted-foreground">Заказ принят {created}.</p>
      <Link href="/app" className={buttonVariants({ variant: "outline" })}>
        К моим проектам
      </Link>
    </section>
  )
}
