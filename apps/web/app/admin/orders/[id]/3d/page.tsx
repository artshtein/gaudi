"use client"

import Link from "next/link"
import { useSearchParams } from "next/navigation"
import { use } from "react"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { Viewer3D, useDesignScene } from "@/components/viewer3d"
import { useOrderDesign } from "@/features/admin/model/hooks"
import { ApiError, errorMessage } from "@/lib/http"

export default function OrderScene({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const asked = Number(useSearchParams().get("version")) || undefined
  const order = useOrderDesign(id)
  const version = asked ?? order.data?.design?.version
  const q = useDesignScene(id, version)
  const back = (
    <Link href={`/admin/orders/${id}`} className="text-sm text-muted-foreground hover:underline">
      ← К заказу
    </Link>
  )
  if (order.isPending || (version !== undefined && q.isPending)) return <LoadingState rows={2} />
  if (order.isError) return <ErrorState message={errorMessage(order.error)} />
  if (version === undefined)
    return <EmptyState title="Проекта ещё нет" text="3D появится после генерации" action={back} />
  if (q.isError) {
    if (q.error instanceof ApiError && q.error.status === 404)
      return <EmptyState title="Такой версии нет" text="Откройте 3D из заказа" action={back} />
    return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
  }
  return (
    <section className="space-y-3">
      {back}
      <h1 className="text-xl font-medium">Заказ в 3D, версия {version}</h1>
      <Viewer3D scene={q.data!} />
    </section>
  )
}
