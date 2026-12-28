"use client"

import { Download } from "lucide-react"

import { useMeasureSheet, type SheetKind } from "@/features/plan/model/measure-sheet"
import { errorMessage } from "@/lib/http"

import s from "./download-plan.module.css"

const FILES: { kind: SheetKind; label: string; pending: string }[] = [
  { kind: "pdf", label: "PDF, лист А3", pending: "Готовим PDF…" },
  { kind: "png", label: "Картинка PNG", pending: "Готовим картинку…" },
  { kind: "svg", label: "Чертёж SVG", pending: "Готовим SVG…" },
]

/** save: сохранить несохранённые правки; false, если не вышло. */
export function DownloadPlan({
  projectId,
  save,
}: {
  projectId: string
  save: () => Promise<boolean>
}) {
  const sheet = useMeasureSheet(projectId, save)
  return (
    <div role="group" aria-labelledby="download-plan" className={s.download}>
      <p id="download-plan">Скачать обмерный план</p>
      <div className={s.files}>
        {FILES.map(({ kind, label, pending }) => {
          const loading = sheet.isPending && sheet.variables === kind
          return (
            <button
              key={kind}
              type="button"
              className={s.file}
              disabled={sheet.isPending}
              aria-busy={loading}
              onClick={() => sheet.mutate(kind)}
            >
              <Download size={16} aria-hidden />
              {loading ? pending : label}
            </button>
          )
        })}
      </div>
      {sheet.isError && (
        <p role="alert" className={s.error}>
          {errorMessage(sheet.error)}
        </p>
      )}
    </div>
  )
}
