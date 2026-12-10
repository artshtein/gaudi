"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"

import { api, call } from "@/lib/http"

const p = (id: string) => ({ params: { path: { project_id: id } } })

export function useTz(projectId: string) {
  return useQuery({
    queryKey: ["tz", projectId],
    queryFn: () => call(() => api.GET("/api/v1/projects/{project_id}/tz", p(projectId))),
    retry: false,
  })
}

export function useResolve(projectId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { conflict_id: string; option_id: string }) =>
      call(() => api.POST("/api/v1/projects/{project_id}/tz/resolve", { ...p(projectId), body })),
    onSuccess: (t) => {
      qc.setQueryData(["tz", projectId], t)
      qc.invalidateQueries({ queryKey: ["project", projectId] })
    },
  })
}

export function useConfirmTz(projectId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () =>
      call(() => api.POST("/api/v1/projects/{project_id}/tz/confirm", p(projectId))),
    onSuccess: (t) => {
      qc.setQueryData(["tz", projectId], t)
      qc.invalidateQueries({ queryKey: ["project", projectId] })
      qc.invalidateQueries({ queryKey: ["projects"] })
    },
  })
}
