"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect, useRef } from "react"

import { ApiError, api, call, type Schemas } from "@/lib/http"

import { normalize, type Model } from "../geometry"
import { useEditor } from "./store"

const p = (id: string) => ({ params: { path: { project_id: id } } })

export function useApartment(projectId: string) {
  return useQuery({
    queryKey: ["apartment", projectId],
    queryFn: () => call(() => api.GET("/api/v1/projects/{project_id}/apartment", p(projectId))),
    refetchOnWindowFocus: false,
  })
}

const toApi = (m: Model) => m as unknown as Schemas["ApartmentModel"]

/** Автосохранение раз в 5 секунд и проверка модели на сервере после каждой правки. */
export function useEditorSync(projectId: string) {
  const qc = useQueryClient()
  const saving = useRef(false)

  const save = async () => {
    const { model, version, dirty, conflict } = useEditor.getState()
    if (!model || !dirty || saving.current || conflict) return
    saving.current = true
    try {
      const a = await call(() =>
        api.PUT("/api/v1/projects/{project_id}/apartment", {
          ...p(projectId),
          body: { model: toApi(model), base_version: version },
        }),
      )
      // если пока сохраняли, модель не менялась, снимаем флаг
      const still = useEditor.getState().model === model
      useEditor.getState().saved(a.version, a.status)
      if (!still) useEditor.setState({ dirty: true })
      qc.invalidateQueries({ queryKey: ["project", projectId] })
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) useEditor.getState().setConflict(true)
    } finally {
      saving.current = false
    }
  }

  useEffect(() => {
    const t = setInterval(save, 5000)
    const onLeave = () => void save()
    window.addEventListener("beforeunload", onLeave)
    return () => {
      clearInterval(t)
      window.removeEventListener("beforeunload", onLeave)
      void save()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId])

  // серверная проверка с задержкой
  const model = useEditor((s) => s.model)
  useEffect(() => {
    if (!model) return
    const t = setTimeout(async () => {
      try {
        const r = await call(() =>
          api.POST("/api/v1/projects/{project_id}/apartment/validate", {
            ...p(projectId),
            body: { model: toApi(model) },
          }),
        )
        if (useEditor.getState().model === model) useEditor.getState().setIssues(r.issues)
      } catch {
        /* проверка повторится при следующей правке */
      }
    }, 500)
    return () => clearTimeout(t)
  }, [model, projectId])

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
      qc.setQueryData(["apartment", projectId], a)
    },
  })
}

export async function detectRooms(projectId: string, model: Model) {
  const r = await call(() =>
    api.POST("/api/v1/projects/{project_id}/apartment/detect-rooms", {
      ...p(projectId),
      body: { model: toApi(model) },
    }),
  )
  return r.polygons as { x: number; y: number }[][]
}

export { normalize }
