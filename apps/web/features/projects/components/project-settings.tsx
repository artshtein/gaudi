"use client"

import { Ellipsis, X } from "lucide-react"
import { useId, useRef, useState } from "react"
import { toast } from "sonner"

import form from "@/app/app/new/project.module.css"
import gallery from "@/features/concepts/components/concepts.module.css"
import { errorMessage, type Project } from "@/lib/http"

import { useArchiveProject, useUpdateProject } from "../model/hooks"
import s from "./project-settings.module.css"

/** Название, адрес и удаление проекта. locked: команда уже готовит проект, удалить нельзя. */
export function ProjectSettings({
  project,
  locked = false,
  className,
}: {
  project: Project
  locked?: boolean
  className?: string
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [open, setOpen] = useState(false)
  const id = useId()
  return (
    <>
      <button
        type="button"
        className={`${s.trigger} ${className ?? ""}`}
        aria-haspopup="dialog"
        aria-label={`Настройки проекта · ${project.title}`}
        onClick={() => {
          setOpen(true)
          dialog.current?.showModal()
        }}
      >
        <Ellipsis size={22} aria-hidden />
      </button>
      <dialog
        ref={dialog}
        className={`${gallery.dialog} ${s.dialog}`}
        aria-labelledby={id}
        onClick={(e) => {
          if (e.target === e.currentTarget) e.currentTarget.close()
        }}
        onClose={() => setOpen(false)}
      >
        <div className={gallery.panel}>
          <div className={`${gallery.bar} ${s.bar}`}>
            <h3 id={id}>Настройки проекта</h3>
            <button
              type="button"
              className={gallery.close}
              aria-label="Закрыть"
              onClick={() => dialog.current?.close()}
            >
              <X size={20} aria-hidden />
            </button>
          </div>
          {open && (
            <Settings project={project} locked={locked} close={() => dialog.current?.close()} />
          )}
        </div>
      </dialog>
    </>
  )
}

function Settings({
  project,
  locked,
  close,
}: {
  project: Project
  locked: boolean
  close: () => void
}) {
  const update = useUpdateProject(project.id)
  const archive = useArchiveProject()
  const [title, setTitle] = useState(project.title)
  const [address, setAddress] = useState(project.address ?? "")
  const [asking, setAsking] = useState(false)
  const id = useId()
  const busy = update.isPending || archive.isPending
  const blank = !title.trim()

  function save(e: React.FormEvent) {
    e.preventDefault()
    if (blank) return
    update.mutate(
      { title: title.trim(), address: address.trim() || null },
      {
        onSuccess: () => {
          toast.success("Изменения сохранены")
          close()
        },
      },
    )
  }

  if (asking)
    return (
      <div className={s.body}>
        <p className={s.question}>Удалить проект «{project.title}»?</p>
        <p className={s.note}>
          План, ответы анкеты и выбранная концепция пропадут из кабинета.
          {project.status !== "order_queued" &&
            " Файлы плана и ваши картинки мы сотрём через 30 дней."}
        </p>
        {archive.error && (
          <p role="alert" className={form.error}>
            {errorMessage(archive.error)}
          </p>
        )}
        <div className={s.actions}>
          <button
            type="button"
            className={`${s.save} ${s.danger}`}
            disabled={busy}
            onClick={() =>
              archive.mutate(project.id, {
                onSuccess: () => {
                  close()
                  toast.success("Проект удалён")
                },
              })
            }
          >
            {archive.isPending ? "Удаляем…" : "Удалить проект"}
          </button>
          {/* фокус на безопасном действии: Enter не удалит проект случайно */}
          <button
            type="button"
            autoFocus
            className={s.link}
            disabled={busy}
            onClick={() => {
              archive.reset()
              setAsking(false)
            }}
          >
            Оставить
          </button>
        </div>
      </div>
    )

  return (
    <form className={s.body} onSubmit={save}>
      <div className={form.field}>
        <label htmlFor={`${id}-title`}>Название проекта</label>
        <input
          id={`${id}-title`}
          value={title}
          maxLength={120}
          aria-invalid={blank}
          aria-describedby={blank ? `${id}-error` : undefined}
          onChange={(e) => setTitle(e.target.value)}
        />
        {blank && (
          <p id={`${id}-error`} className={form.error}>
            Введите название проекта
          </p>
        )}
      </div>
      <div className={form.field}>
        <label htmlFor={`${id}-address`}>
          Адрес или ЖК <span>по желанию</span>
        </label>
        <input
          id={`${id}-address`}
          value={address}
          maxLength={300}
          onChange={(e) => setAddress(e.target.value)}
        />
      </div>
      {update.error && (
        <p role="alert" className={form.error}>
          {errorMessage(update.error)}
        </p>
      )}
      <div className={s.actions}>
        <button type="submit" className={s.save} disabled={busy || blank}>
          {update.isPending ? "Сохраняем…" : "Сохранить"}
        </button>
        {locked ? (
          <p className={s.note}>Команда готовит проект, удалить его сейчас нельзя.</p>
        ) : (
          <button type="button" className={s.link} disabled={busy} onClick={() => setAsking(true)}>
            Удалить проект
          </button>
        )}
      </div>
    </form>
  )
}
