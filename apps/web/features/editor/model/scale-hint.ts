"use client"

import { useEffect } from "react"

import { bounds, type Model } from "../geometry"
import { useEditor } from "./store"

const storageKey = (projectId: string) => `gaudi:scale-guess:${projectId}`
const plan = (m: Model) => `${m.meta.underlay?.key ?? "plan"}|`
/** Отпечаток масштаба: ширина подложки меняется только вместе со всем планом. */
const mark = (m: Model) => plan(m) + (m.meta.underlay?.width_mm ?? bounds(m).w)

const read = (projectId: string) => {
  try {
    return localStorage.getItem(storageKey(projectId))
  } catch {
    return null
  }
}
const write = (projectId: string, value: string) => {
  try {
    localStorage.setItem(storageKey(projectId), value)
  } catch {
    /* без хранилища подсказка живёт до перезагрузки */
  }
  useEditor.setState({ scaleGuess: value })
}

/**
 * Показывать ли «размеры примерные». Сервер отдаёт scale_guess, только пока план не правили,
 * поэтому запоминаем, при какой ширине подложки масштаб был угадан: пересчёт её меняет,
 * отмена возвращает, и подсказка уходит и приходит вместе с ней.
 */
export function useScaleHint(projectId: string, guessed: boolean) {
  const model = useEditor((s) => s.model)
  const guess = useEditor((s) => s.scaleGuess)
  const loaded = model !== null
  useEffect(() => {
    const m = useEditor.getState().model
    if (!m) return
    const stored = read(projectId)
    if (guessed && !stored?.startsWith(plan(m))) write(projectId, mark(m))
    else useEditor.setState({ scaleGuess: stored })
  }, [projectId, guessed, loaded])
  return {
    pending: model !== null && guess === mark(model),
    /** Клиент сверил длину, она верная. */
    confirm: () => model && write(projectId, `${plan(model)}ok`),
  }
}
