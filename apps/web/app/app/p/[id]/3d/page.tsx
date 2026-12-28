"use client"

import { ArrowLeft } from "lucide-react"
import Link from "next/link"
import { use } from "react"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { buttonVariants } from "@/components/ui/button"
import { Viewer3D, useProjectScene } from "@/components/viewer3d"
import { ApiError } from "@/lib/http"

import s from "./view3d.module.css"

export default function Project3DPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const q = useProjectScene(id)
  if (q.isPending) return <LoadingState rows={2} />
  if (q.isError) {
    if (q.error instanceof ApiError && q.error.status === 404)
      return (
        <EmptyState
          title="Плана пока нет"
          text="Сначала добавьте план квартиры, и здесь появится её 3D-вид"
          action={
            <Link href={`/app/p/${id}/plan`} className={buttonVariants()}>
              Добавить план
            </Link>
          }
        />
      )
    return (
      <ErrorState message="3D-вид не открылся. Обновите страницу" onRetry={() => q.refetch()} />
    )
  }
  return (
    <section className={s.view}>
      <h2>Квартира в 3D</h2>
      {q.data.design_version == null && <p>Мебель появится, когда проект будет готов</p>}
      <Viewer3D scene={q.data} />
      {/* /app/p/[id] сам ведёт на текущий шаг: к готовому проекту или туда, где остановились */}
      <Link href={`/app/p/${id}`} className={s.back}>
        <ArrowLeft size={17} aria-hidden />К проекту
      </Link>
    </section>
  )
}
