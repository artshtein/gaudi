"use client"

import { ArrowLeft, Box, Check, Clock3, Download, Maximize2, Plus, X } from "lucide-react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { use, useEffect, useRef, useState } from "react"

import { GaudiMark } from "@/components/gaudi-mark"
import { ErrorState, LoadingState } from "@/components/screen-states"
import { Collage, conceptSlides, Gallery, Photo } from "@/features/concepts/components/concept-card"
import gallery from "@/features/concepts/components/concepts.module.css"
import { useFinish, useOrder } from "@/features/order/model/hooks"
import { ApiError, errorMessage } from "@/lib/http"
import { firstSentences } from "@/lib/sentences"
import { PRICE, READY_IN } from "@/lib/terms"

import s from "./order.module.css"

function date(value: string) {
  return new Date(value).toLocaleString("ru-RU", { dateStyle: "long", timeStyle: "short" })
}

export default function OrderPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const q = useOrder(id)
  const { data: summary } = useFinish(id)
  const dialog = useRef<HTMLDialogElement>(null)
  const [shown, setShown] = useState(0)
  const [expanded, setExpanded] = useState(false)
  const missing = q.error instanceof ApiError && q.error.status === 404

  useEffect(() => {
    if (missing) router.replace(`/app/p/${id}/finish`)
  }, [missing, id, router])

  const header = (
    <div className={`${gallery.top} ${s.top}`}>
      <Link href="/app" className={gallery.brand} aria-label="Gaudi, мои проекты">
        <GaudiMark />
      </Link>
      <div className={gallery.heading}>
        {q.isSuccess ? <p>Статус заказа</p> : <h1>Статус заказа</h1>}
        <span>Шаг 5 из 5</span>
      </div>
      <Link href="/app" className={`${gallery.back} ${s.back}`}>
        <ArrowLeft size={17} aria-hidden />К моим проектам
      </Link>
    </div>
  )
  if (q.isPending || missing || q.isError)
    return (
      <div className={`${gallery.stage} ${s.order}`}>
        {header}
        <div className={`${gallery.state} ${s.state}`}>
          {q.isError && !missing ? (
            <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
          ) : (
            <LoadingState rows={2} />
          )}
        </div>
      </div>
    )

  const order = q.data
  const ready = order.stage === "delivered"
  const cancelled = order.stage === "cancelled"
  const slides = summary ? conceptSlides(summary.concept) : []
  const current = slides[shown]
  const status = ready ? "Готов" : cancelled ? "Отменён" : "В работе"
  const description = summary?.concept.description ?? ""
  const intro = firstSentences(description, 2)
  const Icon = ready ? Check : cancelled ? X : Clock3
  const title = ready ? "Проект готов" : cancelled ? "Заказ отменён" : "Команда готовит ваш проект"
  return (
    <section className={`${gallery.stage} ${s.order}`}>
      <div
        className={`${gallery.backdrop} ${s.picture}`}
        data-cover={summary?.concept.slug}
        aria-hidden="true"
      >
        {slides.map((slide, i) => (
          <span key={slide.room} aria-hidden={i !== shown}>
            <Photo slide={slide} large={i === shown} />
          </span>
        ))}
      </div>
      {header}

      <div className={s.content}>
        <div className={s.message} aria-live="polite">
          <p className={s.date}>
            <span className={s.status}>
              <Icon size={17} aria-hidden />
              {status}
            </span>
            <time dateTime={order.created_at}>Заказ принят {date(order.created_at)}</time>
          </p>
          <h1 key={order.stage}>{title}</h1>
          {ready ? (
            order.pdf_url ? (
              <>
                <p>
                  В PDF собраны планы, схемы освещения и розеток, отделка и мебель. Чертежи удобнее
                  смотреть на компьютере.
                </p>
                <a href={order.pdf_url} download className={gallery.choose}>
                  <Download size={19} aria-hidden /> Скачать проект (PDF)
                </a>
                <Link href={`/app/p/${id}/3d`} className={s.view3d}>
                  <Box size={19} aria-hidden /> Квартира в 3D
                </Link>
              </>
            ) : (
              <p>
                Файл пока не прикреплён. Когда мы его загрузим, здесь появится ссылка на скачивание.
              </p>
            )
          ) : cancelled ? (
            <>
              <p>Вы можете создать новый проект и оформить заказ ещё раз.</p>
              <Link href="/app/new" className={gallery.choose}>
                <Plus size={19} aria-hidden />
                Новый проект
              </Link>
            </>
          ) : (
            <>
              <p>
                Проект будет готов в течение {READY_IN}. Ссылка на PDF появится здесь, страницу
                можно закрыть.
              </p>
              <p className={s.price}>Стоимость {PRICE}. Сейчас платить не нужно.</p>
            </>
          )}
        </div>
        {summary && (
          <div className={s.description}>
            <div className={s.palette} aria-hidden="true">
              {summary.concept.palette.map((color) => (
                <span key={color.hex} style={{ backgroundColor: color.hex }} />
              ))}
            </div>
            <h2>{summary.concept.name}</h2>
            <p className={s.intro}>{intro}</p>
            {current && (
              <Gallery slides={slides} shown={shown} onChange={setShown}>
                <button
                  type="button"
                  className={s.enlarge}
                  aria-haspopup="dialog"
                  onClick={() => {
                    setExpanded(true)
                    dialog.current?.showModal()
                  }}
                >
                  <span>{current.title}</span>
                  <span className={s.more}>
                    О проекте <Maximize2 size={16} aria-hidden />
                  </span>
                </button>
              </Gallery>
            )}
            <p className={s.facts}>
              {summary.total_area_m2.toLocaleString("ru-RU")} м² <span>·</span> Формат{" "}
              {summary.sheet_format}
            </p>
            {ready && order.delivered_at && (
              <p>
                <time dateTime={order.delivered_at}>Подготовлен {date(order.delivered_at)}</time>
              </p>
            )}
          </div>
        )}
      </div>
      <dialog
        ref={dialog}
        className={gallery.dialog}
        aria-labelledby="order-concept"
        onClick={(event) => {
          if (event.target === event.currentTarget) event.currentTarget.close()
        }}
        onClose={() => setExpanded(false)}
      >
        {expanded && summary && current && (
          <div className={gallery.panel}>
            <div className={gallery.bar}>
              <h3 id="order-concept">{summary.concept.name}</h3>
              <button
                type="button"
                className={gallery.close}
                aria-label="Закрыть"
                onClick={() => dialog.current?.close()}
              >
                <X size={20} aria-hidden />
              </button>
            </div>
            <div className={gallery.body}>
              <div className={gallery.view}>
                <Gallery slides={slides} shown={shown} onChange={setShown}>
                  <Collage c={current} labels={false} large />
                  <p>{current.title}</p>
                </Gallery>
              </div>
              <div className={s.summary}>
                <p>{description}</p>
                {summary.highlights.map(({ title, items }) => (
                  <div key={title}>
                    <h4>{title}</h4>
                    <ul>
                      {items.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </dialog>
    </section>
  )
}
