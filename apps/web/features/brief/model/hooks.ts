"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useCallback, useEffect, useRef, useState } from "react"

import { api, ApiError, call, errorMessage } from "@/lib/http"

import type { Answers, BriefConfig } from "../types"
import { overlay, readUnsaved, writeUnsaved } from "./unsaved"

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

export type SaveStatus = "idle" | "saving" | "saved" | "offline" | "error"

const RETRY_MS = 5000
/** Связь пропала или сервер временно лежит: тот же запрос стоит повторить. */
const temporary = (e: unknown) =>
  !(e instanceof ApiError) || e.status >= 500 || e.status === 429 || e.status === 408

/**
 * Локальные ответы + отложенное сохранение изменённых вопросов (PATCH через 700 мс тишины).
 * flush() сохраняет сразу: перед переходом между блоками и завершением.
 * Неподтверждённые ответы лежат ещё и в браузере: обрыв связи и закрытая вкладка их не теряют.
 */
export function useAnswers(projectId: string, initial: Answers) {
  const qc = useQueryClient()
  const [recovered] = useState<Answers>(() => readUnsaved(projectId))
  const [answers, setAnswers] = useState<Answers>(() => overlay(initial, recovered))
  const [status, setStatus] = useState<SaveStatus>("idle")
  // ответы, которые сервер не принял по содержанию: ждут правки и не держат остальные
  const [rejected, setRejected] = useState<Record<string, string>>({})
  const refused = useRef<Record<string, string>>({})
  const pending = useRef<Answers>({ ...recovered })
  const unsaved = useRef<Answers>({ ...recovered })
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const inflight = useRef<Promise<boolean> | null>(null)
  const later = useRef<() => void>(() => {})

  const refuse = useCallback((next: Record<string, string>) => {
    refused.current = next
    setRejected(next)
  }, [])

  const send = useCallback(
    async (leaving = false): Promise<boolean> => {
      const body = pending.current
      if (!Object.keys(body).length) return !Object.keys(refused.current).length
      pending.current = {}
      setStatus("saving")
      try {
        const s = await call(() =>
          api.PATCH("/api/v1/projects/{project_id}/brief", {
            ...p(projectId),
            body: { answers: body },
            keepalive: leaving, // запрос доживёт, даже если вкладку закрыли
          }),
        )
        for (const id of Object.keys(body))
          if (unsaved.current[id] === body[id]) delete unsaved.current[id]
        writeUnsaved(projectId, unsaved.current)
        qc.setQueryData(["brief", projectId], s)
        qc.invalidateQueries({ queryKey: ["project", projectId] })
        const clean = !Object.keys(refused.current).length
        setStatus(clean ? "saved" : "error")
        return clean
      } catch (e) {
        const bad =
          e instanceof ApiError ? (e.details?.question_id as string | undefined) : undefined
        if (bad && bad in body) {
          const { [bad]: value, ...rest } = body
          // пока запрос шёл, ответ могли исправить: тогда новый уже в очереди
          if (!(bad in pending.current)) {
            // вопроса больше нет в анкете (ответ с прошлой версии): исправлять нечего
            if ((e as ApiError).code !== "unknown_question")
              refuse({ ...refused.current, [bad]: errorMessage(e) })
            if (unsaved.current[bad] === value) delete unsaved.current[bad]
            writeUnsaved(projectId, unsaved.current)
          }
          pending.current = { ...rest, ...pending.current }
          if (Object.keys(pending.current).length) return send(leaving)
          setStatus("error")
          return false
        }
        // вернуть несохранённое в очередь
        pending.current = { ...body, ...pending.current }
        setStatus(temporary(e) ? "offline" : "error")
        if (temporary(e)) later.current()
        return false
      }
    },
    [projectId, qc, refuse],
  )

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
      setAnswers((a) => overlay(a, { [qid]: value ?? null }))
      pending.current[qid] = unsaved.current[qid] = value ?? null
      writeUnsaved(projectId, unsaved.current)
      if (qid in refused.current) {
        const rest = { ...refused.current }
        delete rest[qid]
        refuse(rest)
      }
      if (timer.current) clearTimeout(timer.current)
      timer.current = setTimeout(() => void flush(), 700)
    },
    [flush, projectId, refuse],
  )

  useEffect(() => {
    let alive = true
    later.current = () => {
      if (!alive) return
      if (timer.current) clearTimeout(timer.current)
      timer.current = setTimeout(() => void flush(), RETRY_MS)
    }
    // страница закрывается, ждать прошлый запрос некогда
    const onLeave = () => void send(true)
    // телефон вкладку сворачивает, beforeunload там не приходит
    const onHide = () => document.visibilityState === "hidden" && onLeave()
    const onOnline = () => void flush()
    window.addEventListener("beforeunload", onLeave)
    document.addEventListener("visibilitychange", onHide)
    window.addEventListener("online", onOnline)
    if (Object.keys(pending.current).length) void flush() // осталось с прошлого раза
    return () => {
      alive = false
      window.removeEventListener("beforeunload", onLeave)
      document.removeEventListener("visibilitychange", onHide)
      window.removeEventListener("online", onOnline)
      void flush()
    }
  }, [flush, send])

  /** Непринятые ответы сразу после flush(), не дожидаясь перерисовки. */
  const refusedNow = useCallback(() => Object.keys(refused.current), [])

  return { answers, set, flush, status, rejected, refusedNow }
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
