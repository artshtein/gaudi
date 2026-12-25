"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import { use } from "react"

import { ProjectProgress } from "@/components/project-progress"
import step from "@/components/project-step.module.css"
import { ErrorState, LoadingState } from "@/components/screen-states"
import { SiteHeader } from "@/components/site-header"
import concepts from "@/features/concepts/components/concepts.module.css"
import { useProject } from "@/features/projects/model/hooks"
import { errorMessage } from "@/lib/http"

import s from "./plan/choice.module.css"
import view3d from "./3d/view3d.module.css"
import { PlanNavigationProvider } from "./plan/plan-link"
import review from "./plan/review/review.module.css"

export default function ProjectLayout({
  children,
  params,
}: {
  children: React.ReactNode
  params: Promise<{ id: string }>
}) {
  const { id } = use(params)
  const pathname = usePathname()
  const q = useProject(id)
  if (q.isPending) return <LoadingState rows={2} />
  if (q.isError) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
  if (pathname.endsWith("/order")) return <div className={concepts.layout}>{children}</div>
  if (pathname.endsWith("/finish") || pathname.endsWith("/concepts")) {
    return (
      <div className={concepts.layout}>
        <div id="concept-project" className={concepts.projectMenu} popover="auto">
          <SiteHeader project />
          <p>{q.data.title}</p>
        </div>
        {children}
      </div>
    )
  }
  const reviewPlan = pathname.endsWith("/plan/review")
  if (pathname.endsWith("/3d")) {
    return (
      <div className={view3d.layout}>
        <h1 className={s.project}>{q.data.title}</h1>
        {children}
      </div>
    )
  }
  const activeStep = reviewPlan
    ? 1
    : pathname.endsWith("/brief")
      ? 2
      : pathname.endsWith("/tz")
        ? 3
        : null
  if (activeStep) {
    return (
      <div className={reviewPlan ? review.layout : step.layout}>
        <h1 className={s.project}>{q.data.title}</h1>
        {children}
      </div>
    )
  }
  if (/^\/app\/p\/[^/]+\/plan(?:\/(?:upload|templates|no-plan|processing))?$/.test(pathname)) {
    return (
      <div className={s.layout} data-plan-flow={pathname.split("/").at(-1)}>
        <div className={s.content}>
          <h1 className={s.project}>{q.data.title}</h1>
          <PlanNavigationProvider projectId={id}>{children}</PlanNavigationProvider>
        </div>
      </div>
    )
  }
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
