"use client"

import Link from "next/link"
import { use } from "react"

import { ProjectProgress } from "@/components/project-progress"
import { ErrorState, LoadingState } from "@/components/screen-states"
import { useProject } from "@/features/projects/model/hooks"
import { errorMessage } from "@/lib/http"

export default function ProjectLayout({
  children,
  params,
}: {
  children: React.ReactNode
  params: Promise<{ id: string }>
}) {
  const { id } = use(params)
  const q = useProject(id)
  if (q.isPending) return <LoadingState rows={2} />
  if (q.isError) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
  return (
    <div className="space-y-6">
      <div className="space-y-3">
        <Link href="/app" className="text-sm text-muted-foreground hover:underline">
          ← Мои проекты
        </Link>
        <h1 className="text-2xl font-semibold">{q.data.title}</h1>
        <ProjectProgress current={q.data.step.index} />
      </div>
      {children}
    </div>
  )
}
