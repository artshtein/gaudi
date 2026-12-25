import createClient from "openapi-fetch"

import type { components, paths } from "@/lib/api/schema"

export type Schemas = components["schemas"]
export type User = Schemas["UserOut"]
export type Project = Schemas["ProjectOut"]
export type City = Project["city"]

/** Чтение, на которое не ответили за это время, обрываем: повтор делает react-query. */
export const READ_TIMEOUT_MS = 20_000

/**
 * Запрос, потерянный в сети (телефон сменил вышку), не получает ни ответа, ни ошибки, и экран
 * ждёт его вечно. Обрываем только чтение: повторять запись вслепую нельзя.
 */
export async function fetchWithReadTimeout(req: Request): Promise<Response> {
  if (req.method !== "GET") return fetch(req)
  // AbortSignal.any нет в Safari до 17.4, поэтому контроллер свой
  const ctl = new AbortController()
  const stop = () => ctl.abort(req.signal.reason)
  if (req.signal.aborted) stop()
  req.signal.addEventListener("abort", stop)
  const timer = setTimeout(() => ctl.abort(new Error("read timeout")), READ_TIMEOUT_MS)
  try {
    return await fetch(req, { signal: ctl.signal })
  } finally {
    clearTimeout(timer)
    req.signal.removeEventListener("abort", stop)
  }
}

/** Запросы идут на тот же origin: Next.js проксирует /api/v1 в FastAPI (next.config.ts). */
export const api = createClient<paths>({
  baseUrl: "",
  credentials: "include",
  headers: { "x-gaudi-csrf": "1" },
  fetch: fetchWithReadTimeout,
})

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details?: Record<string, unknown>,
  ) {
    super(message)
  }
}

type Result<T> = { data?: T; error?: unknown; response: Response }

function toApiError(status: number, body: unknown): ApiError {
  const b = body as
    | {
        error?: { code?: string; message?: string; details?: Record<string, unknown> }
        detail?: unknown
      }
    | undefined
  if (b?.error?.message)
    return new ApiError(status, b.error.code ?? "error", b.error.message, b.error.details)
  if (status === 422) return new ApiError(status, "validation", validationMessage(b?.detail))
  if (status >= 500)
    return new ApiError(status, "server", "Сервер не отвечает. Попробуйте ещё раз через минуту")
  return new ApiError(status, "error", "Что-то пошло не так. Обновите страницу")
}

function validationMessage(detail: unknown): string {
  if (Array.isArray(detail) && detail.length) {
    const msg = String((detail[0] as { msg?: string }).msg ?? "")
    const clean = msg.replace(/^Value error, /, "")
    if (/[а-яё]/i.test(clean)) return clean
  }
  return "Проверьте, что поля заполнены правильно"
}

let refreshing: Promise<boolean> | null = null

async function refreshSession(): Promise<boolean> {
  refreshing ??= api
    .POST("/api/v1/auth/refresh")
    .then((r) => r.response.ok)
    .finally(() => {
      refreshing = null
    })
  return refreshing
}

/**
 * Выполняет запрос; при 401 один раз обновляет сессию и повторяет.
 * Возвращает данные или бросает ApiError.
 */
export async function call<T>(fn: () => Promise<Result<T>>): Promise<T> {
  let res = await fn()
  if (res.response.status === 401 && (await refreshSession())) {
    res = await fn()
  }
  if (res.error !== undefined || !res.response.ok) {
    throw toApiError(res.response.status, res.error)
  }
  return res.data as T
}

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) return e.message
  return "Нет связи с сервером. Проверьте интернет"
}
