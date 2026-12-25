"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"

import { api, call, type Schemas } from "@/lib/http"

// как LABELS в apps/api/app/domain/order_status.py
export const ORDER_STATUS: Record<string, string> = {
  queued: "В очереди",
  generating: "Генерируется",
  review: "На проверке",
  approved: "Одобрен",
  delivered: "Выдан клиенту",
  failed: "Ошибка генерации",
  cancelled: "Отменён",
}
export const ORDER_FINAL = ["delivered", "cancelled"]
export const MEASURER_STATUS: Record<string, string> = {
  new: "Новая",
  contacted: "Связались",
  done: "Обмер сделан",
  cancelled: "Отменена",
}
export const CITY: Record<string, string> = {
  moscow: "Москва",
  spb: "Санкт-Петербург",
  other: "Другой",
}

export function usePlanJobs(status: "needs_operator" | "done" | "all") {
  return useQuery({
    queryKey: ["admin", "plan-jobs", status],
    queryFn: () =>
      call(() => api.GET("/api/v1/admin/plan-jobs", { params: { query: { status } } })),
    refetchInterval: 30_000,
  })
}

/** «Взять в работу» идемпотентно, поэтому вызываем как запрос при открытии задачи. */
export function useTakeJob(jobId: string) {
  return useQuery({
    queryKey: ["admin", "take", jobId],
    queryFn: () =>
      call(() =>
        api.POST("/api/v1/admin/plan-jobs/{job_id}/take", { params: { path: { job_id: jobId } } }),
      ),
    refetchOnWindowFocus: false,
    retry: false,
  })
}

export function useJobDone() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (jobId: string) =>
      call(() =>
        api.POST("/api/v1/admin/plan-jobs/{job_id}/done", { params: { path: { job_id: jobId } } }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "plan-jobs"] }),
  })
}

export function useAdminTemplates() {
  return useQuery({
    queryKey: ["admin", "templates"],
    queryFn: () => call(() => api.GET("/api/v1/admin/templates")),
  })
}

export function useCreateTemplate() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas["AdminTemplateIn"]) =>
      call(() => api.POST("/api/v1/admin/templates", { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "templates"] }),
  })
}

export function usePatchTemplate() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, ...body }: Schemas["AdminTemplatePatch"] & { id: string }) =>
      call(() =>
        api.PATCH("/api/v1/admin/templates/{template_id}", {
          params: { path: { template_id: id } },
          body,
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "templates"] }),
  })
}

/** Черновик правки шаблона (D-058): запрос идемпотентен, поэтому зовём его при открытии. */
export function useTemplateWorkspace(templateId: string) {
  return useQuery({
    queryKey: ["admin", "template-workspace", templateId],
    queryFn: () =>
      call(() =>
        api.POST("/api/v1/admin/templates/{template_id}/workspace", {
          params: { path: { template_id: templateId } },
          body: { reset: false },
        }),
      ),
    refetchOnWindowFocus: false,
    retry: false,
  })
}

export function useResetTemplateWorkspace(templateId: string) {
  return useMutation({
    mutationFn: () =>
      call(() =>
        api.POST("/api/v1/admin/templates/{template_id}/workspace", {
          params: { path: { template_id: templateId } },
          body: { reset: true },
        }),
      ),
  })
}

const BUSY = ["queued", "generating"]

/** Список заказов обновляется сам: часто, пока проект готовится, иначе ради новых заказов. */
export function ordersPollMs(orders?: { status: string }[]): number {
  return orders?.some((o) => BUSY.includes(o.status)) ? 5_000 : 30_000
}

export function useAdminOrders(status: string) {
  return useQuery({
    queryKey: ["admin", "orders", status],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/admin/orders", { params: { query: { status: status || undefined } } }),
      ),
    refetchInterval: (q) => ordersPollMs(q.state.data),
  })
}

export function usePatchOrder() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      call(() =>
        api.PATCH("/api/v1/admin/orders/{order_id}", {
          params: { path: { order_id: id } },
          body: { status },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "orders"] }),
  })
}

export function useMeasurers(status: string) {
  return useQuery({
    queryKey: ["admin", "measurers", status],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/admin/measurer-requests", {
          params: { query: { status: status || undefined } },
        }),
      ),
  })
}

export function usePatchMeasurer() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      call(() =>
        api.PATCH("/api/v1/admin/measurer-requests/{request_id}", {
          params: { path: { request_id: id } },
          body: { status },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "measurers"] }),
  })
}

export const fmtDate = (s: string) =>
  new Date(s).toLocaleString("ru-RU", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  })

const orderPath = (id: string) => ({ params: { path: { order_id: id } } })

export function useOrderDesign(orderId: string) {
  return useQuery({
    queryKey: ["admin", "order-design", orderId],
    queryFn: () =>
      call(() => api.GET("/api/v1/admin/orders/{order_id}/design", orderPath(orderId))),
    // пока идёт генерация, статус обновляется сам
    refetchInterval: (q) =>
      q.state.data && BUSY.includes(q.state.data.order_status) ? 3000 : false,
  })
}

function useOrderMutation<T>(orderId: string, fn: (v: T) => Promise<Schemas["OrderDesignOut"]>) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: fn,
    // ответ мутации сразу в кэш: флажки и кнопки не оживают со старыми данными до refetch
    onSuccess: (data) => {
      qc.setQueryData(["admin", "order-design", orderId], data)
      return qc.invalidateQueries({ queryKey: ["admin", "orders"] })
    },
  })
}

export function usePatchDesign(orderId: string, version: number) {
  return useOrderMutation(orderId, (body: Schemas["DesignPatchIn"]) =>
    call(() =>
      api.PATCH("/api/v1/admin/orders/{order_id}/design/{version}", {
        params: { path: { order_id: orderId, version } },
        body,
      }),
    ),
  )
}

export function useApproveDesign(orderId: string, version: number) {
  return useOrderMutation(orderId, () =>
    call(() =>
      api.POST("/api/v1/admin/orders/{order_id}/design/{version}/approve", {
        params: { path: { order_id: orderId, version } },
      }),
    ),
  )
}

export function useRegenerate(orderId: string) {
  return useOrderMutation(orderId, (body: Schemas["RegenerateIn"] | undefined) =>
    call(() =>
      api.POST("/api/v1/admin/orders/{order_id}/regenerate", { ...orderPath(orderId), body }),
    ),
  )
}

// как ADMIN_LABELS в apps/api/app/domain/project_status.py
export const PROJECT_STATUS: Record<string, string> = {
  draft: "Черновик",
  plan_pending: "Ждём план",
  plan_recognizing: "Распознаётся план",
  plan_review: "План у клиента на проверке",
  plan_confirmed: "План подтверждён",
  brief_in_progress: "Заполняет анкету",
  brief_done: "Анкета заполнена",
  tz_review: "ТЗ у клиента на проверке",
  tz_confirmed: "ТЗ подтверждено",
  concept_selection: "Выбирает концепцию",
  concept_selected: "Концепция выбрана",
  order_queued: "Заказ создан",
}
type ProjectStatusName = Schemas["ProjectStatus"]

export function useAdminUsers(q: string) {
  return useQuery({
    queryKey: ["admin", "users", q],
    queryFn: () => call(() => api.GET("/api/v1/admin/users", { params: { query: { q } } })),
    placeholderData: (prev) => prev,
  })
}

export function useAdminProjects(f: { q: string; status: string; user: string }) {
  return useQuery({
    queryKey: ["admin", "projects", f],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/admin/projects", {
          params: {
            query: {
              q: f.q,
              status: (f.status || undefined) as ProjectStatusName | undefined,
              user_id: f.user || undefined,
            },
          },
        }),
      ),
    placeholderData: (prev) => prev,
  })
}

export function useAdminProject(id: string) {
  return useQuery({
    queryKey: ["admin", "project", id],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/admin/projects/{project_id}", {
          params: { path: { project_id: id } },
        }),
      ),
  })
}

export function useFunnel(days: number) {
  return useQuery({
    queryKey: ["admin", "funnel", days],
    queryFn: () => call(() => api.GET("/api/v1/admin/funnel", { params: { query: { days } } })),
    placeholderData: (prev) => prev,
  })
}

/** Длительность для людей: «12 мин», «5 ч», «3 дн». */
export function fmtDuration(s: number | null | undefined) {
  if (s == null) return "—"
  if (s < 60) return "меньше минуты"
  if (s < 3600) return `${Math.round(s / 60)} мин`
  if (s < 2 * 86400) return `${Math.round(s / 3600)} ч`
  return `${Math.round(s / 86400)} дн`
}
