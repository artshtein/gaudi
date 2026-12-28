"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"

import { fileType } from "@/lib/file-type"
import { api, call, type Schemas } from "@/lib/http"

const p = (id: string) => ({ params: { path: { project_id: id } } })

export function usePlan(projectId: string, poll = false) {
  return useQuery({
    queryKey: ["plan", projectId],
    queryFn: () => call(() => api.GET("/api/v1/projects/{project_id}/plan", p(projectId))),
    refetchInterval: poll ? 2000 : false,
  })
}

function useInvalidate(projectId: string) {
  const qc = useQueryClient()
  return () => {
    qc.invalidateQueries({ queryKey: ["project", projectId] })
    qc.invalidateQueries({ queryKey: ["plan", projectId] })
    qc.invalidateQueries({ queryKey: ["apartment", projectId] })
    qc.invalidateQueries({ queryKey: ["projects"] })
  }
}

export function useTemplates(filters: { city?: string; q?: string; rooms?: number }) {
  return useQuery({
    queryKey: ["templates", filters],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/templates", {
          params: {
            query: {
              city: filters.city || undefined,
              q: filters.q || undefined,
              rooms: filters.rooms,
            },
          },
        }),
      ),
  })
}

export function useFromTemplate(projectId: string) {
  const done = useInvalidate(projectId)
  return useMutation({
    mutationFn: (template_id: string) =>
      call(() =>
        api.POST("/api/v1/projects/{project_id}/plan/from-template", {
          ...p(projectId),
          body: { template_id },
        }),
      ),
    onSuccess: done,
  })
}

export function useManualPlan(projectId: string) {
  const done = useInvalidate(projectId)
  return useMutation({
    mutationFn: (use_underlay: boolean) =>
      call(() =>
        api.POST("/api/v1/projects/{project_id}/plan/manual", {
          ...p(projectId),
          body: { use_underlay },
        }),
      ),
    onSuccess: done,
  })
}

/** Открыть черновик распознавания, не дожидаясь инженера. */
export function useOpenDraft(projectId: string) {
  const done = useInvalidate(projectId)
  return useMutation({
    mutationFn: () =>
      call(() => api.POST("/api/v1/projects/{project_id}/plan/draft", p(projectId))),
    onSuccess: done,
  })
}

export function useMeasurerRequest(projectId: string) {
  const done = useInvalidate(projectId)
  return useMutation({
    mutationFn: (body: Schemas["MeasurerIn"]) =>
      call(() =>
        api.POST("/api/v1/projects/{project_id}/measurer-request", { ...p(projectId), body }),
      ),
    onSuccess: done,
  })
}

export function useChoosePage(projectId: string) {
  const done = useInvalidate(projectId)
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas["PageIn"]) =>
      call(() => api.POST("/api/v1/projects/{project_id}/plan/page", { ...p(projectId), body })),
    onSuccess: async (plan) => {
      const queryKey = ["plan", projectId]
      await qc.cancelQueries({ queryKey })
      qc.setQueryData(queryKey, plan)
      done()
    },
  })
}

/** Загрузка: presigned POST прямо в хранилище с прогрессом, потом commit. */
export function useUploadPlan(projectId: string) {
  const done = useInvalidate(projectId)
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({
      file,
      area,
      balcony,
      onProgress,
    }: {
      file: File
      /** Площадь по документам: по ней считаем масштаб картинки без размеров. */
      area: number | null
      balcony: number | null
      onProgress: (pct: number) => void
    }) => {
      const up = await call(() =>
        api.POST("/api/v1/projects/{project_id}/plan/upload-url", {
          ...p(projectId),
          body: { filename: file.name.slice(-200), content_type: fileType(file), size: file.size },
        }),
      )
      await new Promise<void>((resolve, reject) => {
        const form = new FormData()
        Object.entries(up.fields).forEach(([k, v]) => form.append(k, v))
        form.append("file", file)
        const xhr = new XMLHttpRequest()
        xhr.open("POST", up.url)
        xhr.upload.onprogress = (e) =>
          e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100))
        xhr.onload = () => (xhr.status < 300 ? resolve() : reject(new Error("upload")))
        xhr.onerror = () => reject(new Error("upload"))
        xhr.send(form)
      })
      return call(() =>
        api.POST("/api/v1/projects/{project_id}/plan/commit", {
          ...p(projectId),
          body: { file_key: up.file_key, area_m2: area, balcony_m2: balcony },
        }),
      )
    },
    onSuccess: async (plan) => {
      const queryKey = ["plan", projectId]
      await qc.cancelQueries({ queryKey })
      qc.setQueryData(queryKey, plan)
      done()
    },
  })
}
