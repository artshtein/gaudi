"use client"

import { fileType } from "@/lib/file-type"
import { api, ApiError, call } from "@/lib/http"

import type { Photo } from "../types"

export const PHOTO_TYPES = ["image/jpeg", "image/png", "image/webp", "image/heic"]
/** Расширения нужны там, где система не знает тип image/heic. */
export const PHOTO_ACCEPT = [...PHOTO_TYPES, "image/heif", ".heic", ".heif"].join(",")
const MAX_BYTES = 25 * 1024 * 1024

const path = (project_id: string, question_id: string) => ({
  params: { path: { project_id, question_id } },
})
const fileName = (photo: Photo) => photo.key.split("/").at(-1)!

/** Адрес постоянный: API проверяет владельца и сам перенаправляет на подписанную ссылку. */
export const photoUrl = (projectId: string, questionId: string, photo: Photo) =>
  `/api/v1/projects/${projectId}/brief/photos/${questionId}/${fileName(photo)}`

const uploads = new Set<Promise<unknown>>()

/** Загрузка продолжается, даже если клиент ушёл из раздела: завершение анкеты её дождётся. */
export function trackUpload(run: Promise<unknown>) {
  uploads.add(run)
  void run.finally(() => uploads.delete(run))
}

export async function uploadsSettled() {
  while (uploads.size) await Promise.allSettled([...uploads])
}

/** Загружает картинку и возвращает список картинок вопроса с сервера. */
export async function uploadPhoto(projectId: string, questionId: string, file: File) {
  const type = fileType(file)
  if (!PHOTO_TYPES.includes(type))
    throw new ApiError(400, "file_type", "Подойдёт JPG, PNG, WEBP или HEIC")
  if (file.size > MAX_BYTES)
    throw new ApiError(400, "file_size", "Картинка больше 25 МБ. Уменьшите её и добавьте снова")
  const up = await call(() =>
    api.POST("/api/v1/projects/{project_id}/brief/photos/{question_id}/upload-url", {
      ...path(projectId, questionId),
      body: { filename: file.name.slice(-200), content_type: type, size: file.size },
    }),
  )
  const form = new FormData()
  Object.entries(up.fields).forEach(([k, v]) => form.append(k, v))
  form.append("file", file)
  const sent = await fetch(up.url, { method: "POST", body: form })
  if (!sent.ok) throw new ApiError(sent.status, "upload", "Не загрузилась. Попробуйте ещё раз")
  const r = await call(() =>
    api.POST("/api/v1/projects/{project_id}/brief/photos/{question_id}/commit", {
      ...path(projectId, questionId),
      body: { file_key: up.file_key },
    }),
  )
  return r.photos
}

export async function deletePhoto(projectId: string, questionId: string, photo: Photo) {
  try {
    await call(() =>
      api.DELETE("/api/v1/projects/{project_id}/brief/photos/{question_id}/{name}", {
        params: {
          path: { project_id: projectId, question_id: questionId, name: fileName(photo) },
        },
      }),
    )
  } catch (e) {
    // уже удалена в другой вкладке: для клиента результат тот же
    if (!(e instanceof ApiError && e.status === 404)) throw e
  }
}

/** Список картинок ведёт сервер, а пометки свежее в браузере: их ещё могли не сохранить. */
export function mergeTags(server: Photo[], local: Photo[]): Photo[] {
  const tags = new Map(local.map((p) => [p.key, p.tags]))
  return server.map((p) => ({ ...p, tags: tags.get(p.key) ?? p.tags }))
}
