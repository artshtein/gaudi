"use client"

import { useMutation } from "@tanstack/react-query"

import { api, ApiError, call } from "@/lib/http"

export type SheetKind = "pdf" | "png" | "svg"

function saveFile(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement("a")
  a.href = url
  a.download = name
  document.body.append(a)
  a.click()
  a.remove()
  // Safari читает файл уже после клика, поэтому адрес живёт ещё минуту
  setTimeout(() => URL.revokeObjectURL(url), 60_000)
}

/** Скачивает обмерный план. Сервер рисует сохранённую версию, поэтому сначала сохраняем правки. */
export function useMeasureSheet(projectId: string, save: () => Promise<boolean>) {
  return useMutation({
    mutationFn: async (kind: SheetKind) => {
      if (!(await save()))
        throw new ApiError(0, "not_saved", "Не получилось сохранить план. Попробуйте ещё раз")
      const o = { params: { path: { project_id: projectId } }, parseAs: "blob" as const }
      const blob = await call<Blob>(() =>
        kind === "pdf"
          ? api.GET("/api/v1/projects/{project_id}/apartment/measure.pdf", o)
          : kind === "png"
            ? api.GET("/api/v1/projects/{project_id}/apartment/measure.png", o)
            : api.GET("/api/v1/projects/{project_id}/apartment/measure.svg", o),
      )
      saveFile(blob, `Обмерный план.${kind}`)
    },
  })
}
