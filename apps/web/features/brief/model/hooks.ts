"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useCallback, useEffect, useRef, useState } from "react"

import { api, call } from "@/lib/http"

import type { Answers, BriefConfig } from "../types"

const p = (id: string) => ({ params: { path: { project_id: id } } })

export function useBriefConfig() {
  return useQuery({
    queryKey: ["brief-config"],
    queryFn: async () =>
      (await call(() => api.GET("/api/v1/brief/config"))) as unknown as BriefConfig,
    staleTime: Infinity,
  })
}

export function useBriefState(projectId: string) {
  return useQuery({
    queryKey: ["brief", projectId],
    queryFn: () => call(() => api.GET("/api/v1/projects/{project_id}/brief", p(projectId))),
    refetchOnWindowFocus: false,
  })
}

export type SaveStatus = "idle" | "saving" | "saved" | "error"

/**
 * Локальные ответы + отложенное сохранение изменённых вопросов (PATCH через 700 мс тишины).
 * flush() сохраняет сразу: перед переходом между блоками и завершением.
 */
export function useAnswers(projectId: string, initial: Answers | undefined) {
  const qc = useQueryClient()
  const [answers, setAnswers] = useState<Answers>(initial ?? {})
  const [status, setStatus] = useState<SaveStatus>("idle")
  const pending = useRef<Record<string, unknown>>({})
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const loaded = useRef(false)

  useEffect(() => {
    if (initial && !loaded.current) {
      loaded.current = true
      setAnswers(initial)
    }
  }, [initial])

  const inflight = useRef<Promise<boolean> | null>(null)

  const send = useCallback(async () => {
    const body = pending.current
    if (!Object.keys(body).length) return true
    pending.current = {}
    setStatus("saving")
    try {
      const s = await call(() =>
        api.PATCH("/api/v1/projects/{project_id}/brief", {
          ...p(projectId),
          body: { answers: body },
        }),
      )
      qc.setQueryData(["brief", projectId], s)
      qc.invalidateQueries({ queryKey: ["project", projectId] })
      setStatus("saved")
      return true
    } catch {
      // вернуть несохранённое в очередь, следующая правка попробует снова
      pending.current = { ...body, ...pending.current }
      setStatus("error")
      return false
    }
  }, [projectId, qc])

  /** true, когда на сервере всё: ждёт и то сохранение, которое уже в пути. */
  const flush = useCallback(async () => {
    if (timer.current) clearTimeout(timer.current)
    while (inflight.current) await inflight.current
    const run = send().finally(() => {
      inflight.current = null
    })
    inflight.current = run
    return run
  }, [send])

  const set = useCallback(
    (qid: string, value: unknown) => {
      setAnswers((a) => {
        const next = { ...a }
        if (value === undefined) delete next[qid]
        else next[qid] = value
        return next
      })
      pending.current[qid] = value === undefined ? null : value
      if (timer.current) clearTimeout(timer.current)
      timer.current = setTimeout(() => void flush(), 700)
    },
    [flush],
  )

  useEffect(() => {
    // страница закрывается, ждать прошлый запрос некогда
    const onLeave = () => void send()
    window.addEventListener("beforeunload", onLeave)
    return () => {
      window.removeEventListener("beforeunload", onLeave)
      void flush()
    }
  }, [flush, send])

  return { answers, set, flush, status }
}

export function useCompleteBrief(projectId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () =>
      call(() => api.POST("/api/v1/projects/{project_id}/brief/complete", p(projectId))),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["project", projectId] })
      qc.invalidateQueries({ queryKey: ["projects"] })
      qc.invalidateQueries({ queryKey: ["brief", projectId] })
    },
  })
}
