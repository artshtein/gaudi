"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"

import { api, call } from "@/lib/http"

const p = (id: string) => ({ params: { path: { project_id: id } } })

export function useConcepts(projectId: string) {
  return useQuery({
    queryKey: ["concepts", projectId],
    queryFn: () => call(() => api.GET("/api/v1/projects/{project_id}/concepts", p(projectId))),
    retry: false,
  })
}

export function useMoreConcepts(projectId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () =>
      call(() => api.POST("/api/v1/projects/{project_id}/concepts/more", p(projectId))),
    onSuccess: (c) => qc.setQueryData(["concepts", projectId], c),
  })
}

export function useSelectConcept(projectId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (slug: string) =>
      call(() =>
        api.POST("/api/v1/projects/{project_id}/concepts/select", {
          ...p(projectId),
          body: { slug },
        }),
      ),
    onSuccess: (c) => {
      qc.setQueryData(["concepts", projectId], c)
      qc.invalidateQueries({ queryKey: ["project", projectId] })
      qc.invalidateQueries({ queryKey: ["projects"] })
    },
  })
}
