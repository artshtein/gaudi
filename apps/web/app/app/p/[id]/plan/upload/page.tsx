"use client"

import { ArrowRight } from "lucide-react"
import { useRouter } from "next/navigation"
import { use, useState } from "react"

import { Progress } from "@/components/ui/progress"
import { useChoosePage, usePlan, useUploadPlan } from "@/features/plan/model/hooks"
import { ApiError, errorMessage } from "@/lib/http"

import { PlanNext } from "../plan-link"
import project from "../../../../new/project.module.css"
import frame from "../choice.module.css"
import s from "./upload.module.css"

const ACCEPT = ".pdf,.jpg,.jpeg,.png,.webp,.heic,.heif,application/pdf,image/*"

const AREA_MIN = 10
const AREA_MAX = 500
const BALCONY_MAX = 100

/** «54,3» и «54.3» это число, пустое поле null, остальное NaN. */
const number = (v: string) => (v.trim() ? Number(v.trim().replace(",", ".")) : null)

function PlanDrawing() {
  return (
    <svg
      className={s.drawing}
      viewBox="0 0 152 116"
      fill="none"
      stroke="currentColor"
      aria-hidden="true"
    >
      <g strokeWidth=".8" opacity=".8">
        <path d="M6 9h138M14 4v13M68 4v13M136 4v13M10 13l8-8m46 8 8-8m60 8 8-8M5 18v92m-4-87h8m-8 81h8" />
        <path d="M26 21h29v4H26zM86 21h34v4H86zM134 45h4v32h-4zM40 21v4m63-4v4m31 36h4" />
        <path d="M48 69V53a16 16 0 0 1 16 16M52 87H36a16 16 0 0 0 16 16M87 104V86a18 18 0 0 1 18 18" />
      </g>
      <path strokeWidth="3.5" d="M26 23H14v81h73m18 0h31V77m0-32V23h-16m-34 0H55" />
      <path strokeWidth="2.4" d="M68 23v46h-4m-16 0H14m38 0v18m32-15h20m10 0h22" />
      <g opacity=".85">
        <path d="M17 33h28v26H17zM24 33v26m-7-13h7M17 72h11v29H17zM17 30v-4h8v4zM17 62h8v4h-8zM116 101V88h17v13z" />
        <rect x="81" y="34" width="13" height="27" rx="2" />
        <path d="M81 43h13m-13 9h13M84 34v27" />
        <circle cx="109" cy="48" r="7" />
      </g>
    </svg>
  )
}

export default function UploadPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const upload = useUploadPlan(id)
  const choose = useChoosePage(id)
  const existing = usePlan(id)
  const [pct, setPct] = useState(0)
  const [drag, setDrag] = useState(false)
  const [replace, setReplace] = useState(false)
  const [selection, setSelection] = useState<{ source: string | null; index: number } | null>(null)
  const [area, setArea] = useState("")
  const [balcony, setBalcony] = useState("")
  const [areaError, setAreaError] = useState<"plan-area" | "plan-balcony" | null>(null)
  const plan = existing.data
  const processing = () => router.push(`/app/p/${id}/plan/processing`)

  const start = (file: File | undefined) => {
    if (!file || upload.isPending) return
    const m2 = number(area)
    const out = number(balcony)
    const wrong =
      (m2 !== null && !(m2 >= AREA_MIN && m2 <= AREA_MAX)) || (m2 === null && out !== null)
        ? "plan-area"
        : out !== null && !(out >= 0 && out <= BALCONY_MAX)
          ? "plan-balcony"
          : null
    if (wrong) {
      setAreaError(wrong)
      document.getElementById(wrong)?.focus()
      return
    }
    setPct(0)
    upload.mutate(
      { file, area: m2, balcony: out, onProgress: setPct },
      {
        onSuccess: (p) => {
          if (p.pages.length > 1 && p.chosen_page === null) setReplace(false)
          else processing()
        },
      },
    )
  }

  if (!replace && plan && plan.pages.length > 1 && plan.chosen_page === null) {
    const selected =
      (selection?.source === plan.source_id &&
        plan.pages.find((pg) => pg.index === selection.index)) ||
      plan.pages.find((pg) => pg.index === plan.suggested_page) ||
      plan.pages[0]
    const page = selected.index
    return (
      <section className={frame.choice}>
        <div className={s.copy}>
          <h2>На какой странице план квартиры?</h2>
          <p>
            {plan.suggested_page != null
              ? `Похоже, план на странице ${plan.suggested_page + 1}. Проверьте, что на ней видны все комнаты.`
              : "Выберите лист, где видны все комнаты, стены и размеры."}
          </p>
          <button
            type="button"
            className={s.link}
            disabled={choose.isPending}
            onClick={() => {
              choose.reset()
              upload.reset()
              setReplace(true)
            }}
          >
            Выбрать другой файл
          </button>
        </div>
        <div className={s.pages}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img className={s.preview} src={selected.url} alt={`Выбрана страница ${page + 1}`} />
          <div className={s.strip} role="group" aria-label="Страницы PDF">
            {plan.pages.map((pg) => (
              <button
                key={pg.index}
                type="button"
                disabled={choose.isPending}
                onClick={() => setSelection({ source: plan.source_id, index: pg.index })}
                aria-pressed={page === pg.index}
                aria-label={`Страница ${pg.index + 1}`}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={pg.url} alt="" />
                {pg.index + 1}
              </button>
            ))}
          </div>
          {choose.error && (
            <p className={s.error} role="alert">
              {errorMessage(choose.error)}
            </p>
          )}
          <PlanNext>
            <button
              type="button"

              onClick={() =>
                choose.mutate(
                  { page, source_id: plan.source_id },
                  {
                    onSuccess: processing,
                    onError: (error) => {
                      if (error instanceof ApiError && error.status === 409) void existing.refetch()
                    },
                  },
                )
              }
              disabled={choose.isPending}
            >
              {choose.isPending ? "Сохраняем…" : "Дальше"}
              <ArrowRight size={19} aria-hidden />
            </button>
          </PlanNext>
        </div>
      </section>
    )
  }

  const busy = upload.isPending || upload.isSuccess || choose.isSuccess || choose.isPending
  return (
    <section className={frame.choice}>
      <div className={s.copy}>
        <h2>Загрузите план квартиры</h2>
        <p>
          Поищите план в договоре долевого участия, на сайте застройщика или на Циане. Подойдёт и
          фото плана БТИ.
        </p>
        <div className={s.area}>
          <div>
            <label htmlFor="plan-area">Площадь, м²</label>
            <input
              id="plan-area"
              inputMode="decimal"
              autoComplete="off"
              placeholder="54,3"
              value={area}
              disabled={busy}
              aria-invalid={areaError === "plan-area"}
              aria-describedby="plan-area-hint"
              onChange={(e) => {
                setArea(e.target.value)
                setAreaError(null)
              }}
            />
          </div>
          <div>
            <label htmlFor="plan-balcony">Балкон, лоджия, м²</label>
            <input
              id="plan-balcony"
              inputMode="decimal"
              autoComplete="off"
              placeholder="нет"
              value={balcony}
              disabled={busy}
              aria-invalid={areaError === "plan-balcony"}
              aria-describedby="plan-area-hint"
              onChange={(e) => {
                setBalcony(e.target.value)
                setAreaError(null)
              }}
            />
          </div>
          <p id="plan-area-hint" role={areaError ? "alert" : undefined}>
            {areaError === "plan-area"
              ? `Введите площадь от ${AREA_MIN} до ${AREA_MAX} м²`
              : areaError
                ? "Введите площадь балкона числом или оставьте поле пустым"
                : "Из договора. По площади рассчитаем размеры, если на плане их нет. Можно не заполнять."}
          </p>
        </div>
      </div>
      <div
        className={s.picker}
        onDrop={(e) => e.preventDefault()}
        onDragOver={(e) => e.preventDefault()}
      >
        {existing.isPending || busy ? (
          <div className={s.zone} role="status">
            <PlanDrawing />
            {existing.isPending ? (
              "Проверяем план…"
            ) : (
              <>
                <span>
                  {pct < 100 && upload.isPending ? `Загружаем: ${pct}%` : "Готовим план…"}
                </span>
                <Progress
                  className={s.progress}
                  value={upload.isPending ? pct : 100}
                  aria-label="Загрузка плана"
                />
              </>
            )}
          </div>
        ) : existing.isError ? (
          <div className={s.zone}>
            <p role="alert">{errorMessage(existing.error)}</p>
            <button type="button" className={project.submit} onClick={() => existing.refetch()}>
              Повторить
            </button>
          </div>
        ) : (
          <label
            onDragOver={(e) => {
              e.preventDefault()
              setDrag(true)
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault()
              setDrag(false)
              start(e.dataTransfer.files[0])
            }}
            className={s.zone}
            data-drag={drag}
          >
            <PlanDrawing />
            <span className={s.prompt}>{drag ? "Отпустите файл" : "Перетащите файл сюда"}</span>
            <span className={`${project.submit} ${s.select}`}>Выбрать файл</span>
            <span className={s.hint} id="formats">
              PDF, JPG, PNG, WEBP или HEIC до 25 МБ
            </span>
            <input
              type="file"
              accept={ACCEPT}
              className="sr-only"
              aria-label="Файл плана"
              aria-describedby="formats"
              onChange={(e) => {
                start(e.target.files?.[0])
                e.target.value = ""
              }}
            />
          </label>
        )}
        {upload.error && (
          <p className={s.error} role="alert">
            {upload.error.message === "upload"
              ? "Файл не загрузился. Проверьте интернет и попробуйте ещё раз"
              : errorMessage(upload.error)}
          </p>
        )}
      </div>
    </section>
  )
}
