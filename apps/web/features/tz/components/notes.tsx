"use client"

import { Plus, X } from "lucide-react"
import { useEffect, useRef, useState } from "react"
import { toast } from "sonner"

import step from "@/components/project-step.module.css"
import { errorMessage, type Schemas } from "@/lib/http"

import { useParseNotes, useSaveNotes } from "../model/hooks"
import s from "./notes.module.css"
import tz from "./tz.module.css"

const MAX_ITEMS = 20
const MAX_LENGTH = 300

/** «Особые пожелания»: как мы поняли свободный текст клиента. Сам текст всегда рядом. */
export function Notes({
  projectId,
  notes,
  disabled,
  onEditing,
}: {
  projectId: string
  notes: Schemas["TzNotes"]
  disabled?: boolean
  /** открыта правка: экран не даёт уйти дальше и потерять её */
  onEditing: (editing: boolean) => void
}) {
  const { mutate, isPending } = useParseNotes(projectId)
  const save = useSaveNotes(projectId)
  const [draft, setDraft] = useState<string[] | null>(null)
  const asked = useRef("")
  const form = useRef<HTMLFormElement>(null)
  const edit = useRef<HTMLButtonElement>(null)
  const closed = useRef(false)

  useEffect(() => {
    // один запрос на текст за открытие экрана, повторы отсекает и сервер
    if (notes.status !== "pending" || asked.current === notes.text) return
    asked.current = notes.text
    mutate()
  }, [notes.status, notes.text, mutate])

  const close = () => {
    setDraft(null)
    onEditing(false)
    closed.current = true
  }
  // фокус возвращаем после перерисовки: раньше кнопки «Поправить пункты» ещё нет, а ref на неё
  // пустой до самого появления
  useEffect(() => {
    if (draft || !closed.current || !edit.current) return
    closed.current = false
    edit.current.focus()
  })
  const focusLast = () =>
    requestAnimationFrame(() => {
      const fields = form.current?.querySelectorAll("textarea")
      fields?.[fields.length - 1]?.focus()
    })

  if (draft)
    return (
      <form
        ref={form}
        className={s.form}
        aria-label="Правка пожеланий"
        onSubmit={(e) => {
          e.preventDefault()
          save.mutate(draft, { onSuccess: close, onError: (e) => toast.error(errorMessage(e)) })
        }}
      >
        <ul>
          {draft.map((item, i) => (
            <li key={i}>
              <textarea
                aria-label={`Пожелание ${i + 1}`}
                value={item}
                rows={2}
                maxLength={MAX_LENGTH}
                onChange={(e) => setDraft(draft.map((x, k) => (k === i ? e.target.value : x)))}
              />
              <button
                type="button"
                className={s.remove}
                aria-label={`Удалить пожелание ${i + 1}`}
                onClick={() => {
                  setDraft(draft.filter((_, k) => k !== i))
                  focusLast()
                }}
              >
                <X size={17} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
        <div className={s.actions}>
          {draft.length < MAX_ITEMS && (
            <button
              type="button"
              className={step.link}
              onClick={() => {
                setDraft([...draft, ""])
                focusLast()
              }}
            >
              <Plus size={16} aria-hidden /> Добавить пункт
            </button>
          )}
          <button type="submit" className={step.link} disabled={save.isPending}>
            {save.isPending ? "Сохраняем…" : "Сохранить пункты"}
          </button>
          <button type="button" className={step.link} disabled={save.isPending} onClick={close}>
            Отменить
          </button>
        </div>
      </form>
    )

  const waiting = isPending || notes.status === "running"
  if (notes.status !== "parsed")
    return (
      <>
        <p className={`${tz.details} ${s.text}`}>{notes.text}</p>
        <p role="status" className={s.note}>
          {waiting && "Раскладываем ваш текст по пунктам. ТЗ можно читать дальше."}
        </p>
      </>
    )

  return (
    <>
      {notes.items.length > 0 && (
        <>
          <p className={s.note}>Мы поняли вас так. Если что-то не так, поправьте.</p>
          <ul className={tz.details}>
            {notes.items.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </>
      )}
      <button
        ref={edit}
        type="button"
        className={step.link}
        disabled={disabled}
        onClick={() => {
          setDraft(notes.items.length ? notes.items : [""])
          onEditing(true)
        }}
      >
        {notes.items.length ? "Поправить пункты" : "Добавить пункты"}
      </button>
      <p className={s.note}>Вашими словами:</p>
      <p className={s.text}>{notes.text}</p>
    </>
  )
}
