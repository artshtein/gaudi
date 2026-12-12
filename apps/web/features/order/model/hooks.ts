"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"

import { api, call } from "@/lib/http"

const p = (id: string) => ({ params: { path: { project_id: id } } })

export function useFinish(projectId: string) {
  return useQuery({
    queryKey: ["finish", projectId],
    queryFn: () => call(() => api.GET("/api/v1/projects/{project_id}/finish", p(projectId))),
    retry: false,
  })
}

export function useOrder(projectId: string) {
  return useQuery({
    queryKey: ["order", projectId],
    queryFn: () => call(() => api.GET("/api/v1/projects/{project_id}/order", p(projectId))),
    retry: false,
    // пока проект готовят, раз в полминуты проверяем, не выдан ли
    refetchInterval: (q) => (q.state.data?.stage === "preparing" ? 30_000 : false),
  })
}

export function useCreateOrder(projectId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => call(() => api.POST("/api/v1/projects/{project_id}/order", p(projectId))),
    onSuccess: (o) => {
      qc.setQueryData(["order", projectId], o)
      qc.invalidateQueries({ queryKey: ["finish", projectId] })
      qc.invalidateQueries({ queryKey: ["project", projectId] })
      qc.invalidateQueries({ queryKey: ["projects"] })
    },
  })
}
