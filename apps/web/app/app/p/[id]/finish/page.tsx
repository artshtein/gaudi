"use client"

import { ArrowLeft, ArrowRight, ChevronRight, Files, Maximize2, Pencil, X } from "lucide-react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { use, useEffect, useRef, useState } from "react"
import { toast } from "sonner"

import { ErrorState, LoadingState } from "@/components/screen-states"
import { StepNavigation } from "@/components/step-navigation"
import {
  Collage,
  conceptSlides,
  Gallery,
  Photo,
  ProjectMenu,
} from "@/features/concepts/components/concept-card"
import gallery from "@/features/concepts/components/concepts.module.css"
import { PlanPreview } from "@/features/editor/components/plan-svg"
import { normalize } from "@/features/editor/geometry"
import { useCreateOrder, useFinish } from "@/features/order/model/hooks"
import { ApiError, errorMessage } from "@/lib/http"
import { plural } from "@/lib/plural"

import s from "./finish.module.css"

type Preview = "sheets" | "plan" | "concept" | "brief"

const BACK: Record<string, string> = {
  concept_not_selected: "concepts",
  tz_not_confirmed: "tz",
  brief_not_done: "brief",
  plan_not_confirmed: "plan",
}
const STAGE = {
  base: "Планировка и концепция",
  tech: "Рабочие чертежи",
  final: "Общий вид и смета",
} as const

export default function FinishPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const q = useFinish(id)
  const order = useCreateOrder(id)
  const dialog = useRef<HTMLDialogElement>(null)
  const [preview, setPreview] = useState<Preview | null>(null)
  const [shown, setShown] = useState(0)
  const back = q.error instanceof ApiError ? BACK[q.error.code] : undefined

  useEffect(() => {
    if (back) router.replace(`/app/p/${id}/${back}`)
  }, [back, id, router])

  // После смены концепции в кеше ещё может быть итог с предыдущим вариантом.
  if (q.isPending || (q.isFetching && !q.isFetchedAfterMount) || back || q.isError)
    return (
      <div className={gallery.state}>
        <ProjectMenu />
        <h1>Проверка проекта</h1>
        {q.isError && !back ? (
          <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
        ) : (
          <LoadingState rows={3} />
        )}
      </div>
    )
  const f = q.data
  const ordered = f.order !== null || order.isSuccess
  const editable = !ordered && !order.isPending
  const path = `/app/p/${id}`
  const model = normalize(f.apartment)
  const slides = conceptSlides(f.concept)
  const area = `${f.total_area_m2.toLocaleString("ru-RU")} м²`
  const count = `${f.sheets_total} ${plural(f.sheets_total, "лист", "листа", "листов")} ${f.sheet_format}`
  const contentsLabel = ordered ? "Состав по заданию" : "Что будет в проекте"
  const titles = {
    brief: "Главное из задания",
    plan: `План квартиры, ${area}`,
    concept: f.concept.name,
    sheets: `${ordered ? contentsLabel : "Состав проекта"}, ${count}`,
  }
  function open(view: Preview) {
    setPreview(view)
    dialog.current?.showModal()
  }

  return (
    <section className={`${gallery.stage} ${s.summary}`}>
      {slides[shown] && (
        <button
          type="button"
          className={gallery.backdrop}
          data-cover={shown === 0 ? f.concept.slug : undefined}
          aria-label="Рассмотреть концепцию"
          aria-haspopup="dialog"
          onClick={() => open("concept")}
        >
          <span>
            <Photo key={slides[shown].image} slide={slides[shown]} large />
          </span>
        </button>
      )}
      <div className={gallery.top}>
        <ProjectMenu />
        <div className={`${gallery.heading} ${s.heading}`}>
          <p>Проверка проекта</p>
          <span>Шаг 5 из 5</span>
        </div>
        {f.sheets.length ? (
          <button
            type="button"
            className={s.contents}
            aria-haspopup="dialog"
            aria-label={`${contentsLabel}: ${count}`}
            onClick={() => open("sheets")}
          >
            <Files aria-hidden size={21} />
            <span>
              {contentsLabel}
              <small>{count}</small>
            </span>
            <ChevronRight aria-hidden size={17} />
          </button>
        ) : (
          <p className={s.empty}>Список листов пока недоступен.</p>
        )}
      </div>
      <div className={s.main}>
        <div className={s.intro}>
          <h1>{ordered ? "Заказ оформлен" : "Всё готово к созданию проекта"}</h1>
          {!ordered && (
            <p>
              Проверьте план, задание и концепцию. После создания проекта изменить их уже не
              получится.
            </p>
          )}
        </div>
        <div className={s.review}>
          <div className={s.row}>
            {model.walls.length ? (
              <button
                type="button"
                className={s.cover}
                aria-haspopup="dialog"
                aria-label="Увеличить план"
                onClick={() => open("plan")}
              >
                <PlanPreview model={model} className={s.plan} />
              </button>
            ) : (
              <span>План пока недоступен</span>
            )}
            <div>
              <h2>План квартиры</h2>
              <p>{area}</p>
            </div>
            {editable && (
              <Link className={s.link} href={`${path}/plan/review`} aria-label="Изменить план">
                <Pencil size={14} aria-hidden /> Изменить
              </Link>
            )}
          </div>
          <div className={s.row}>
            {f.highlights.length ? (
              <button
                type="button"
                aria-haspopup="dialog"
                onClick={() => open("brief")}
                className={s.brief}
              >
                <span>
                  Главное из задания <ChevronRight size={17} aria-hidden />
                </span>
                <small>{f.highlights[0].items[0]}</small>
              </button>
            ) : (
              <p>Пока нет данных о задании.</p>
            )}
            {editable && (
              <Link className={s.link} href={`${path}/tz`}>
                Всё задание
              </Link>
            )}
          </div>
          <div className={s.row}>
            <button
              className={s.concept}
              type="button"
              aria-haspopup="dialog"
              onClick={() => open("concept")}
              disabled={!slides.length}
              aria-describedby="concept-palette"
            >
              <span className={s.palette} aria-hidden>
                {f.concept.palette.map((c) => (
                  <span key={c.code} title={c.name} style={{ background: c.hex }} />
                ))}
              </span>
              <span id="concept-palette" className="sr-only">
                Палитра — {f.concept.palette.map((color) => color.name).join(", ")}
              </span>
              <span>Концепция «{f.concept.name}»</span>
              {slides.length ? <Maximize2 size={16} aria-hidden /> : "Фотографии пока недоступны"}
            </button>
            {editable && (
              <Link className={s.link} href={`${path}/concepts`} aria-label="Изменить концепцию">
                <Pencil size={14} aria-hidden /> Изменить
              </Link>
            )}
          </div>
        </div>
      </div>
      <StepNavigation
        current={5}
        immersive
        back={
          !ordered && (
            <button
              type="button"
              disabled={order.isPending}
              onClick={() => router.push(`${path}/concepts`)}
            >
              <ArrowLeft size={17} aria-hidden /> Назад
            </button>
          )
        }
        next={
          ordered ? (
            <button type="button" onClick={() => router.push(`${path}/order`)}>
              К статусу заказа <ArrowRight size={19} aria-hidden />
            </button>
          ) : (
            <button
              type="button"
              disabled={order.isPending}
              onClick={() =>
                order.mutate(undefined, {
                  onSuccess: () => router.push(`${path}/order`),
                  onError: (e) => toast.error(errorMessage(e)),
                })
              }
            >
              {order.isPending ? "Создаём…" : "Создать проект"} <ArrowRight size={19} aria-hidden />
            </button>
          )
        }
      />
      <dialog
        ref={dialog}
        data-preview={preview}
        className={`${gallery.dialog} ${s.dialog}`}
        aria-labelledby="preview-title"
        onClick={(e) => {
          if (e.target === e.currentTarget) e.currentTarget.close()
        }}
        onClose={() => setPreview(null)}
      >
        <div className={gallery.panel}>
          <div className={gallery.bar}>
            <h3 id="preview-title">{preview && titles[preview]}</h3>
            <button
              type="button"
              aria-label="Закрыть"
              className={gallery.close}
              onClick={() => dialog.current?.close()}
            >
              <X size={20} aria-hidden />
            </button>
          </div>
          {preview && (
            <div key={preview} className={s.detail}>
              {preview === "brief" && (
                <div className={s.highlights}>
                  {f.highlights.map((h) => (
                    <div key={h.title}>
                      <h4>{h.title}</h4>
                      <ul>
                        {h.items.map((i) => (
                          <li key={i}>{i}</li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </div>
              )}
              {preview === "plan" && <PlanPreview model={model} className={s.plan} />}
              {preview === "concept" && slides[shown] && (
                <Gallery slides={slides} shown={shown} onChange={setShown}>
                  <Collage c={slides[shown]} labels={false} large />
                  <p>{slides[shown].title}</p>
                </Gallery>
              )}
              {preview === "sheets" &&
                (["base", "tech", "final"] as const).map((stage) => {
                  const sheets = f.sheets.filter((sheet) => sheet.stage === stage)
                  return (
                    sheets.length > 0 && (
                      <div key={stage} className={s.stage}>
                        <h4>{STAGE[stage]}</h4>
                        <ol data-stage={stage}>
                          {sheets.map((sheet) => (
                            <li key={sheet.number}>
                              <span>{sheet.number}</span>
                              <span>{sheet.title}</span>
                              {sheet.scale && <span>{sheet.scale}</span>}
                            </li>
                          ))}
                        </ol>
                      </div>
                    )
                  )
                })}
            </div>
          )}
        </div>
      </dialog>
    </section>
  )
}
