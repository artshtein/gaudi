"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"

import { ApiError, api, call, type Project, type User } from "@/lib/http"
import { projectHref } from "@/features/projects/model/routes"

export const meKey = ["me"] as const

export function useMe() {
  return useQuery<User | null>({
    queryKey: meKey,
    queryFn: async () => {
      try {
        return await call(() => api.GET("/api/v1/auth/me"))
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null
        throw e
      }
    },
    staleTime: 60_000,
  })
}

export function useConsent() {
  return useQuery({
    queryKey: ["consent"],
    queryFn: () => call(() => api.GET("/api/v1/consents/current")),
    staleTime: Infinity,
  })
}

export type RegisterInput = {
  name: string
  email: string
  password: string
  consent_version: string
}

export function useRegister() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: RegisterInput) => call(() => api.POST("/api/v1/auth/register", { body })),
    onSuccess: (user) => qc.setQueryData(meKey, user),
  })
}

export function useLogin() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: { email: string; password: string }) => {
      const user = await call(() => api.POST("/api/v1/auth/login", { body }))
      const projects = await call(() => api.GET("/api/v1/projects"))
      return { user, projects }
    },
    onSuccess: ({ user, projects }) => {
      qc.setQueryData(meKey, user)
      qc.setQueryData(["projects"], projects)
    },
  })
}

/** Куда вести после входа (SPEC 5.1): один незаконченный проект → сразу на его шаг. */
export function afterLoginHref(projects: Project[], next: string | null): string {
  if (next && next.startsWith("/app")) return next
  const unfinished = projects.filter((p) => p.status !== "order_queued")
  if (projects.length === 1 && unfinished.length === 1) return projectHref(unfinished[0])
  return "/app"
}

export function useLogout() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => call(() => api.POST("/api/v1/auth/logout")),
    onSettled: () => {
      qc.clear()
      qc.setQueryData(meKey, null)
    },
  })
}
