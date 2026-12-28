"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { use, useEffect, useState } from "react"
import { toast } from "sonner"

import { ErrorState, LoadingState } from "@/components/screen-states"
import { Button } from "@/components/ui/button"
import {
  useAdminTemplates,
  usePatchTemplate,
  useResetTemplateWorkspace,
  useTemplateWorkspace,
} from "@/features/admin/model/hooks"
import { PlanEditor } from "@/features/editor/components/plan-editor"
import { normalize } from "@/features/editor/geometry"
import { useApartment, useEditorSync } from "@/features/editor/model/hooks"
import { useEditor } from "@/features/editor/model/store"
import { errorMessage } from "@/lib/http"

export default function TemplatePlan({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const ws = useTemplateWorkspace(id)

  if (ws.isPending) return <LoadingState rows={2} />
  if (ws.isError)
    return <ErrorState message={errorMessage(ws.error)} onRetry={() => ws.refetch()} />
  return <Editor templateId={id} projectId={ws.data.project_id} />
}

function Editor({ templateId, projectId }: { templateId: string; projectId: string }) {
  const router = useRouter()
  const templates = useAdminTemplates()
  const t = templates.data?.find((x) => x.id === templateId)
  const q = useApartment(projectId, true)
  const { save } = useEditorSync(projectId, true)
  const patch = usePatchTemplate()
  const reset = useResetTemplateWorkspace(templateId)
  const [confirmReset, setConfirmReset] = useState(false)
  // после «Начать заново» редактор скрыт, пока в него не загрузится новая версия:
  // иначе загрузка придёт после первой правки и перемонтирует поля
  const [reloading, setReloading] = useState(false)
  const issues = useEditor((s) => s.issues)
  const loaded = useEditor((s) => s.model !== null)

  useEffect(() => {
    if (q.data) {
      useEditor.getState().load(normalize(q.data.model), q.data.version, q.data.status)
      useEditor.getState().setIssues(q.data.issues)
      setReloading(false)
    }
    return () => useEditor.getState().load(null as never, 0, "draft")
    // загружаем один раз на версию с сервера
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q.data?.version, q.dataUpdatedAt])

  if (q.isPending) return <LoadingState rows={2} />
  if (q.isError) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
  if (!loaded || reloading) return <LoadingState rows={2} />
  const errors = issues.filter((i) => i.level === "error").length

  const toTemplate = async () => {
    // в шаблон уходит то, что лежит на сервере: без успешного сохранения не переносим
    let ok = await save()
    if (ok && useEditor.getState().dirty) ok = await save() // правили во время сохранения
    if (!ok || useEditor.getState().dirty) {
      toast.error(
        useEditor.getState().conflict
          ? "План черновика изменили в другом окне. Обновите страницу"
          : "Не удалось сохранить черновик, попробуйте ещё раз",
      )
      return
    }
    patch.mutate(
      { id: templateId, source_project_id: projectId },
      {
        onSuccess: () => {
          toast.success("План шаблона обновлён")
          router.push("/admin/templates")
        },
        onError: (e) => toast.error(errorMessage(e)),
      },
    )
  }

  const startOver = () =>
    reset.mutate(undefined, {
      // кнопки вернутся, когда свежий план уже в редакторе: правка до этого пропала бы
      onSuccess: () => {
        setReloading(true)
        setConfirmReset(false)
        q.refetch()
      },
      onError: (e) => toast.error(errorMessage(e)),
    })

  return (
    <section className="space-y-3">
      <div>
        <Link
          href="/admin/templates"
          className="text-sm text-muted-foreground underline-offset-2 hover:underline"
        >
          ← Шаблоны ЖК
        </Link>
        <h1 className="text-xl font-medium">
          План шаблона{t ? `: ${t.complex_name}${t.building ? `, ${t.building}` : ""}` : ""}
        </h1>
        <p className="text-sm text-muted-foreground">
          Правки сохраняются в черновик. Клиенты увидят новый план после «Сохранить в шаблон».
          Проекты, где шаблон уже выбран, не изменятся.
        </p>
      </div>
      <PlanEditor
        projectId={projectId}
        operator
        footer={
          <div className="flex flex-wrap items-center gap-3 border-t pt-3">
            {errors > 0 && (
              <span className="text-sm text-destructive">Ошибок на плане: {errors}</span>
            )}
            {confirmReset ? (
              <span className="flex flex-wrap items-center gap-2 text-sm">
                <span className="text-muted-foreground">Правки черновика пропадут</span>
                <Button
                  variant="destructive"
                  size="sm"
                  disabled={reset.isPending}
                  onClick={startOver}
                >
                  Да, начать заново
                </Button>
                <Button variant="ghost" size="sm" onClick={() => setConfirmReset(false)}>
                  Оставить
                </Button>
              </span>
            ) : (
              <Button variant="outline" onClick={() => setConfirmReset(true)}>
                Начать заново
              </Button>
            )}
            <Button
              className="ml-auto"
              disabled={errors > 0 || patch.isPending}
              onClick={toTemplate}
            >
              Сохранить в шаблон
            </Button>
          </div>
        }
      />
    </section>
  )
}
