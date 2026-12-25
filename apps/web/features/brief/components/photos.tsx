"use client"

import { Check, ImagePlus, X } from "lucide-react"
import { useParams } from "next/navigation"
import { useEffect, useRef, useState } from "react"
import { toast } from "sonner"

import { errorMessage } from "@/lib/http"
import { cn } from "@/lib/utils"

import {
  deletePhoto,
  mergeTags,
  PHOTO_TYPES,
  photoUrl,
  trackUpload,
  uploadPhoto,
} from "../model/photos"
import type { Photo } from "../types"
import s from "./photos.module.css"
import type { Props } from "./question"
import control from "./question.module.css"

/** Свои картинки клиента с пометками. Пометки это options вопроса, предел это limit. */
export function Photos({ q, value, onChange }: Props) {
  const { id: projectId } = useParams<{ id: string }>()
  const list = Array.isArray(value) ? (value as Photo[]) : []
  const limit = q.limit ?? 10
  const latest = useRef(list)
  latest.current = list
  const mounted = useRef(true)
  const add = useRef<HTMLInputElement>(null)
  const refocus = useRef(false)
  const [busy, setBusy] = useState("")
  const [error, setError] = useState("")

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  // кнопка удаления исчезла вместе с картинкой, а поле включается только после отрисовки
  useEffect(() => {
    if (busy || !refocus.current) return
    refocus.current = false
    add.current?.focus()
  }, [busy])

  const change = (next: Photo[]) => {
    latest.current = next
    onChange(next.length ? next : undefined)
  }
  const fail = (text: string) => {
    if (mounted.current) setError(text)
    else toast.error(text)
  }

  // Загрузка идёт дальше, если клиент перешёл к другому разделу: ответ обновит экран анкеты.
  const upload = async (files: File[]) => {
    const chosen = files.slice(0, limit - latest.current.length)
    const problems: string[] = []
    setError("")
    for (const [i, file] of chosen.entries()) {
      setBusy(chosen.length > 1 ? `Загружаем ${i + 1} из ${chosen.length}` : "Загружаем картинку")
      try {
        change(mergeTags(await uploadPhoto(projectId, q.id, file), latest.current))
      } catch (e) {
        problems.push(`${file.name}: ${errorMessage(e)}`)
      }
    }
    if (chosen.length < files.length)
      problems.push(`Можно добавить не больше ${limit}, лишние не загрузили`)
    setBusy("")
    if (problems.length) fail(problems.join(". "))
  }

  const remove = async (photo: Photo) => {
    setError("")
    setBusy("Удаляем картинку")
    try {
      await deletePhoto(projectId, q.id, photo)
      change(latest.current.filter((p) => p.key !== photo.key))
    } catch (e) {
      fail(errorMessage(e))
    }
    setBusy("")
    refocus.current = true
  }

  const toggle = (photo: Photo, tag: string) =>
    change(
      latest.current.map((p) =>
        p.key === photo.key
          ? {
              ...p,
              tags: p.tags.includes(tag) ? p.tags.filter((t) => t !== tag) : [...p.tags, tag],
            }
          : p,
      ),
    )

  const full = list.length >= limit
  return (
    <div role="group" aria-labelledby={`${q.id}-t`}>
      {list.length > 0 && (
        <ul className={s.list}>
          {list.map((photo, i) => (
            <li key={photo.key} className={s.card}>
              <div className={s.frame}>
                {/* eslint-disable-next-line @next/next/no-img-element -- presigned URL */}
                <img src={photoUrl(projectId, q.id, photo)} alt={`Ваша картинка ${i + 1}`} />
                <button
                  type="button"
                  className={s.remove}
                  aria-label={`Удалить картинку ${i + 1}`}
                  disabled={!!busy}
                  onClick={() => void remove(photo)}
                >
                  <X size={17} aria-hidden />
                </button>
              </div>
              <div role="group" aria-label={`Что нравится на картинке ${i + 1}`} className={s.tags}>
                {(q.options ?? []).map((o) => {
                  const on = photo.tags.includes(o.id)
                  return (
                    <button
                      key={o.id}
                      type="button"
                      role="checkbox"
                      aria-checked={on}
                      className={cn(control.control, s.tag)}
                      onClick={() => toggle(photo, o.id)}
                    >
                      {on && <Check size={14} aria-hidden />}
                      {o.label}
                    </button>
                  )
                })}
              </div>
            </li>
          ))}
        </ul>
      )}
      <div className={s.actions}>
        <label className={cn(control.control, s.add)} data-disabled={full || !!busy}>
          <ImagePlus size={18} aria-hidden />
          Добавить картинки
          <input
            ref={add}
            type="file"
            multiple
            accept={PHOTO_TYPES.join(",")}
            className="sr-only"
            disabled={full || !!busy}
            onChange={(e) => {
              const files = Array.from(e.target.files ?? [])
              e.target.value = ""
              if (files.length) trackUpload(upload(files))
            }}
          />
        </label>
        <span role="status" className={s.count}>
          {busy ? `${busy}…` : `${list.length} из ${limit}`}
        </span>
      </div>
      {error && (
        <p role="alert" className={control.error}>
          {error}
        </p>
      )}
    </div>
  )
}
