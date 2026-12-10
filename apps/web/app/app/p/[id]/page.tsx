"use client"

import { useRouter } from "next/navigation"
import { use, useEffect } from "react"

import { LoadingState } from "@/components/screen-states"
import { useProject } from "@/features/projects/model/hooks"
import { projectHref } from "@/features/projects/model/routes"

/** /app/p/[id] ведёт на текущий шаг проекта (SPEC раздел 7). */
export default function ProjectIndex({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const { data } = useProject(id)
  const router = useRouter()
  useEffect(() => {
    if (data) router.replace(projectHref(data))
  }, [data, router])
  return <LoadingState rows={1} />
}
