"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"

import { api, call, type City, type Project, type Schemas } from "@/lib/http"

export const projectsKey = ["projects"] as const

export function useProjects() {
  return useQuery({
    queryKey: projectsKey,
    queryFn: () => call(() => api.GET("/api/v1/projects")),
  })
}

export function useProject(id: string) {
  return useQuery({
    queryKey: ["project", id],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/projects/{project_id}", { params: { path: { project_id: id } } }),
      ),
  })
}

export function useCreateProject() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { title?: string; city: City; address?: string | null }) =>
      call(() => api.POST("/api/v1/projects", { body })),
    onSuccess: (p: Project) => {
      qc.setQueryData(["project", p.id], p)
      qc.invalidateQueries({ queryKey: projectsKey })
    },
  })
}

export function useUpdateProject(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas["ProjectPatch"]) =>
      call(() =>
        api.PATCH("/api/v1/projects/{project_id}", { params: { path: { project_id: id } }, body }),
      ),
    onSuccess: (p: Project) => {
      qc.setQueryData(["project", id], p)
      return qc.invalidateQueries({ queryKey: projectsKey })
    },
  })
}

export function useArchiveProject() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) =>
      call(() =>
        api.DELETE("/api/v1/projects/{project_id}", { params: { path: { project_id: id } } }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: projectsKey }),
  })
}

export function track(name: string, props: Record<string, unknown> = {}, projectId?: string) {
  // аналитика не должна ломать путь клиента: ошибки глотаем
  void api
    .POST("/api/v1/events", { body: { name, props, project_id: projectId ?? null } })
    .catch(() => undefined)
}
