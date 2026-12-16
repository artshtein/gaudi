"use client"

import { useQuery } from "@tanstack/react-query"

import { api, call } from "@/lib/http"

export function useProjectScene(projectId: string) {
  return useQuery({
    queryKey: ["scene", projectId],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/projects/{project_id}/scene", {
          params: { path: { project_id: projectId } },
        }),
      ),
    retry: false,
  })
}

export function useDesignScene(orderId: string, version: number | undefined) {
  return useQuery({
    queryKey: ["admin-scene", orderId, version],
    enabled: version !== undefined,
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/admin/orders/{order_id}/design/{version}/scene", {
          params: { path: { order_id: orderId, version: version ?? 0 } },
        }),
      ),
    retry: false,
  })
}
