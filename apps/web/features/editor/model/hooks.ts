"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect, useRef } from "react"

import { ApiError, api, call, type Schemas } from "@/lib/http"

import { normalize, type Model } from "../geometry"
import { useEditor } from "./store"

const p = (id: string) => ({ params: { path: { project_id: id } } })
const toApi = (m: Model) => m as unknown as Schemas["ApartmentModel"]

/** Один редактор на клиента и инженера: operator переключает запросы на /admin/projects/... */
function apartmentApi(projectId: string, operator: boolean) {
  const o = p(projectId)
  return {
    get: () =>
      operator
        ? call(() => api.GET("/api/v1/admin/projects/{project_id}/apartment", o))
        : call(() => api.GET("/api/v1/projects/{project_id}/apartment", o)),
    put: (body: Schemas["ApartmentSave"]) =>
      operator
        ? call(() => api.PUT("/api/v1/admin/projects/{project_id}/apartment", { ...o, body }))
        : call(() => api.PUT("/api/v1/projects/{project_id}/apartment", { ...o, body })),
    validate: (body: Schemas["ApartmentCheck"]) =>
      operator
        ? call(() =>
            api.POST("/api/v1/admin/projects/{project_id}/apartment/validate", { ...o, body }),
          )
        : call(() => api.POST("/api/v1/projects/{project_id}/apartment/validate", { ...o, body })),
    detect: (body: Schemas["ApartmentCheck"]) =>
      operator
        ? call(() =>
            api.POST("/api/v1/admin/projects/{project_id}/apartment/detect-rooms", { ...o, body }),
          )
        : call(() =>
            api.POST("/api/v1/projects/{project_id}/apartment/detect-rooms", { ...o, body }),
          ),
  }
}

export function useApartment(projectId: string, operator = false) {
  return useQuery({
    queryKey: ["apartment", projectId, operator],
    queryFn: () => apartmentApi(projectId, operator).get(),
    refetchOnWindowFocus: false,
  })
}

/** Автосохранение раз в 5 секунд и проверка модели на сервере после каждой правки. */
export function useEditorSync(projectId: string, operator = false) {
  const remote = apartmentApi(projectId, operator)
  const qc = useQueryClient()
  const inflight = useRef<Promise<boolean> | null>(null)

  /** Сохраняет модель и ждёт уже идущее сохранение. true: сохранение прошло (если правили
   * во время него, dirty снова true); false: конфликт версий или ошибка сети. */
  const save = async (): Promise<boolean> => {
    while (inflight.current) await inflight.current
    const { model, version, dirty, conflict } = useEditor.getState()
    if (conflict) return false
    if (!model || !dirty) return true
    const run = (async () => {
      try {
        const a = await remote.put({ model: toApi(model), base_version: version })
        // если пока сохраняли, модель не менялась, снимаем флаг
        const still = useEditor.getState().model === model
        useEditor.getState().saved(a.version, a.status)
        if (!still) useEditor.setState({ dirty: true })
        qc.invalidateQueries({ queryKey: ["project", projectId] })
        return true // правки, сделанные во время сохранения, остаются в dirty
      } catch (e) {
        if (e instanceof ApiError && e.status === 409) useEditor.getState().setConflict(true)
        return false
      }
    })()
    inflight.current = run
    try {
      return await run
    } finally {
      inflight.current = null
    }
  }

  useEffect(() => {
    const t = setInterval(save, 5000)
    const onLeave = () => void save()
    // на телефоне вкладку сворачивают, а не закрывают: beforeunload там не приходит
    const onHide = () => document.visibilityState === "hidden" && onLeave()
    window.addEventListener("beforeunload", onLeave)
    document.addEventListener("visibilitychange", onHide)
    return () => {
      clearInterval(t)
      window.removeEventListener("beforeunload", onLeave)
      document.removeEventListener("visibilitychange", onHide)
      void save()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, operator])

  // серверная проверка с задержкой
  const model = useEditor((s) => s.model)
  useEffect(() => {
    if (!model) return
    const t = setTimeout(async () => {
      try {
        const r = await remote.validate({ model: toApi(model) })
        if (useEditor.getState().model === model) useEditor.getState().setIssues(r.issues)
      } catch {
        /* проверка повторится при следующей правке */
      }
    }, 500)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [model, projectId, operator])

  return { save }
}

export function useConfirmPlan(projectId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (version: number) =>
      call(() =>
        api.POST("/api/v1/projects/{project_id}/apartment/confirm", {
          ...p(projectId),
          body: { base_version: version },
        }),
      ),
    onSuccess: (a) => {
      useEditor.getState().saved(a.version, a.status)
      qc.invalidateQueries({ queryKey: ["project", projectId] })
      qc.invalidateQueries({ queryKey: ["projects"] })
      qc.setQueryData(["apartment", projectId, false], a)
    },
  })
}

export async function detectRooms(projectId: string, model: Model, operator = false) {
  const r = await apartmentApi(projectId, operator).detect({ model: toApi(model) })
  return r.polygons as { x: number; y: number }[][]
}

export { normalize }
