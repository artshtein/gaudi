"use client"

import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { use, useEffect } from "react"
import { toast } from "sonner"

import { ErrorState, LoadingState } from "@/components/screen-states"
import { Button } from "@/components/ui/button"
import { useJobDone, useTakeJob } from "@/features/admin/model/hooks"
import { PlanEditor } from "@/features/editor/components/plan-editor"
import { normalize } from "@/features/editor/geometry"
import { useEditorSync } from "@/features/editor/model/hooks"
import { useEditor } from "@/features/editor/model/store"
import { errorMessage } from "@/lib/http"

export default function OperatorPlan({ params }: { params: Promise<{ jobId: string }> }) {
  const { jobId } = use(params)
  const projectId = useSearchParams().get("project") ?? ""
  const router = useRouter()
  const take = useTakeJob(jobId)
  const done = useJobDone()
  const { save } = useEditorSync(projectId, true)
  const issues = useEditor((s) => s.issues)
  const loaded = useEditor((s) => s.model !== null)

  useEffect(() => {
    if (take.data) {
      useEditor.getState().load(normalize(take.data.model), take.data.version, take.data.status)
      useEditor.getState().setIssues(take.data.issues)
    }
    return () => useEditor.getState().load(null as never, 0, "draft")
  }, [take.data])

  if (take.isPending) return <LoadingState rows={2} />
  if (take.isError)
    return <ErrorState message={errorMessage(take.error)} onRetry={() => take.refetch()} />
  if (!loaded) return <LoadingState rows={2} />
  const errors = issues.filter((i) => i.level === "error").length
  // места на плане показывает полоса проверки в редакторе
  const recognized = (take.data.recognition_issues ?? []).filter(
    (i) => !i.element_id && i.code !== "validation",
  )

  const finish = async () => {
    let ok = await save()
    if (ok && useEditor.getState().dirty) ok = await save() // правили во время сохранения
    if (!ok || useEditor.getState().dirty) {
      toast.error("Не удалось сохранить план, попробуйте ещё раз")
      return
    }
    done.mutate(jobId, {
      onSuccess: () => {
        toast.success("План вернули клиенту на проверку")
        router.push("/admin/plans")
      },
      onError: (e) => toast.error(errorMessage(e)),
    })
  }

  return (
    <section className="space-y-3">
      <div>
        <Link href="/admin/plans" className="text-sm text-muted-foreground hover:underline">
          ← Очередь планов
        </Link>
        <h1 className="text-xl font-medium">План клиента</h1>
        <p className="text-sm text-muted-foreground">
          Обведите стены по подложке, задайте масштаб по длинной стене, расставьте проёмы, стояки и
          щиток. Клиент увидит план после «Готово».
        </p>
      </div>
      {recognized.length > 0 && (
        <div className="rounded border border-amber-300 bg-amber-50 p-3 text-sm">
          <p className="font-medium">Распознавание просит проверить:</p>
          <ul className="mt-1 list-disc pl-5">
            {recognized.map((i, k) => (
              <li key={`${i.code}-${i.element_id ?? k}`}>{i.text}</li>
            ))}
          </ul>
        </div>
      )}
      <PlanEditor
        projectId={projectId}
        operator
        underlayUrl={take.data.underlay_url}
        footer={
          <div className="flex flex-wrap items-center gap-3 border-t pt-3">
            {errors > 0 && (
              <span className="text-sm text-destructive">Ошибок на плане: {errors}</span>
            )}
            <Button className="ml-auto" disabled={errors > 0 || done.isPending} onClick={finish}>
              Готово, вернуть клиенту
            </Button>
          </div>
        }
      />
    </section>
  )
}
