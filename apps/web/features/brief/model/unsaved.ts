import type { Answers } from "../types"

/** Ответы, которые сервер ещё не подтвердил. Лежат в браузере, чтобы пережить обрыв связи и
 * закрытую вкладку; после сохранения запись удаляется. */
const MAX_AGE_MS = 7 * 24 * 3600 * 1000
const key = (projectId: string) => `gaudi:brief:${projectId}`

export function readUnsaved(projectId: string, now = Date.now()): Answers {
  try {
    const raw = JSON.parse(localStorage.getItem(key(projectId)) ?? "null") as {
      at?: number
      answers?: Answers
    } | null
    if (!raw?.answers || typeof raw.answers !== "object" || !raw.at) return {}
    if (now - raw.at > MAX_AGE_MS) {
      localStorage.removeItem(key(projectId))
      return {}
    }
    return raw.answers
  } catch {
    return {}
  }
}

export function writeUnsaved(projectId: string, answers: Answers, now = Date.now()) {
  try {
    if (Object.keys(answers).length)
      localStorage.setItem(key(projectId), JSON.stringify({ at: now, answers }))
    else localStorage.removeItem(key(projectId))
  } catch {
    // хранилище закрыто или полное: ответы остаются в памяти вкладки
  }
}

/** null в очереди означает «ответ стёрли». */
export function overlay(answers: Answers, unsaved: Answers): Answers {
  const next = { ...answers }
  for (const [id, value] of Object.entries(unsaved)) {
    if (value === null) delete next[id]
    else next[id] = value
  }
  return next
}
