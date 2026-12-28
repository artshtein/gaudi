"use client"

import { ArrowLeft, ArrowRight, Check, ChevronDown, ImageIcon, Maximize, X } from "lucide-react"
import { useEffect, useId, useRef, useState, type TouchEvent } from "react"

import { GaudiMark } from "@/components/gaudi-mark"
import { StepNavigation } from "@/components/step-navigation"
import type { Schemas } from "@/lib/http"

import s from "./concepts.module.css"

const MATERIALS: [keyof Schemas["ConceptMaterials"], string][] = [
  ["floor", "Пол"],
  ["walls", "Стены"],
  ["kitchen_fronts", "Фасады кухни"],
  ["backsplash", "Фартук"],
  ["bath_tile", "Санузел"],
  ["textile", "Текстиль"],
  ["metal", "Металл"],
]

type Slide = Schemas["Collage"]

export function ProjectMenu() {
  return (
    <button
      type="button"
      className={s.brand}
      aria-label="Меню проекта"
      popoverTarget="concept-project"
    >
      <GaudiMark />
      <ChevronDown size={16} aria-hidden />
    </button>
  )
}

export function Photo({ slide, large = false }: { slide: Slide; large?: boolean }) {
  // При смене кадра оставляем исходное разрешение до конца плавного перехода.
  const [fullSize, setFullSize] = useState(large)
  if (large && !fullSize) setFullSize(true)
  const [fallback, setFallback] = useState<"jpeg" | "placeholder" | null>(null)
  if (!slide.image || fallback === "placeholder")
    return (
      <span className={s.fallback}>
        <ImageIcon aria-hidden />
        {slide.title}
      </span>
    )
  // В API остаётся путь к JPEG для миниатюр и PDF. Крупный кадр запрашиваем только при просмотре.
  const src = fullSize && !fallback ? slide.image.replace(/\.jpg$/, ".webp") : slide.image
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={src}
      alt={slide.title}
      onError={() => setFallback(src === slide.image ? "placeholder" : "jpeg")}
    />
  )
}

export function Collage({
  c,
  labels = true,
  large = false,
}: {
  c: Slide
  labels?: boolean
  large?: boolean
}) {
  return (
    <figure className={s.figure}>
      <div className={s.collage}>
        <Photo key={c.room} slide={c} large={large} />
        {labels &&
          c.callouts.map((k, i) => (
            <span
              key={i}
              className={s.callout}
              style={{
                left: `clamp(24%, ${k.x * 100}%, 76%)`,
                top: `clamp(24%, ${k.y * 100}%, 76%)`,
              }}
            >
              <span>{k.label}</span>
              <b aria-hidden>{i + 1}</b>
            </span>
          ))}
      </div>
      {labels && (
        <figcaption className={s.legend}>
          <ol>
            {c.callouts.map((k, i) => (
              <li key={i}>{k.label}</li>
            ))}
          </ol>
        </figcaption>
      )}
    </figure>
  )
}

export function Gallery({
  slides,
  shown,
  onChange,
  children,
  controls,
}: {
  slides: Slide[]
  shown: number
  onChange: (i: number) => void
  children: React.ReactNode
  controls?: React.ReactNode
}) {
  const id = useId()
  return (
    <div>
      <div id={id} role="tabpanel" aria-labelledby={`${id}-${shown}`}>
        {children}
      </div>
      {controls}
      <div className={s.tabs} role="tablist" aria-label="Коллажи">
        {slides.map((slide, i) => (
          <button
            key={slide.room}
            type="button"
            role="tab"
            id={`${id}-${i}`}
            aria-controls={id}
            aria-label={slide.title}
            title={slide.title}
            tabIndex={i === shown ? 0 : -1}
            aria-selected={i === shown}
            onClick={() => onChange(i)}
            onKeyDown={(e) => {
              const count = slides.length
              const next = {
                ArrowRight: (i + 1) % count,
                ArrowLeft: (i + count - 1) % count,
                Home: 0,
                End: count - 1,
              }[e.key]
              if (next === undefined) return
              e.preventDefault()
              onChange(next)
              document.getElementById(`${id}-${next}`)?.focus({ preventScroll: true })
            }}
          >
            <Photo slide={slide} />
          </button>
        ))}
      </div>
    </div>
  )
}

export function conceptSlides(c: Schemas["ConceptOut"]) {
  // Первым показываем интерьер. Образцы материалов остаются в галерее.
  return [
    ...c.collages.filter((x) => x.room !== "moodboard"),
    ...c.collages.filter((x) => x.room === "moodboard"),
  ]
}

export function ConceptCard({
  c,
  chosen,
  active,
  back,
  children,
  onSelect,
  busy,
}: {
  c: Schemas["ConceptOut"]
  chosen: boolean
  active: boolean
  back: React.ReactNode
  children: React.ReactNode
  onSelect: () => void
  busy?: boolean
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const viewer = useRef<HTMLDialogElement>(null)
  const origin = useRef<{ x: number; y: number } | null>(null)
  const body = useRef<HTMLDivElement>(null)
  const titleId = useId()
  const [labels, setLabels] = useState(false)
  const slides = conceptSlides(c)
  const [shown, setShown] = useState(0)
  const current = slides[shown]
  const count = slides.length
  const move = (delta: number) => setShown((i) => (i + delta + count) % count)
  const swipe = {
    onTouchStart(e: TouchEvent) {
      const touch = e.touches[0]
      origin.current = e.touches.length === 1 ? { x: touch.clientX, y: touch.clientY } : null
    },
    onTouchEnd(e: TouchEvent) {
      const start = origin.current
      origin.current = null
      if (!start || e.changedTouches.length !== 1) return
      const end = e.changedTouches[0]
      const dx = start.x - end.clientX
      const dy = start.y - end.clientY
      if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 2) move(Math.sign(dx))
    },
  }
  useEffect(() => {
    if (!active) return
    function arrows(e: KeyboardEvent) {
      if (
        e.defaultPrevented ||
        e.ctrlKey ||
        e.metaKey ||
        e.altKey ||
        dialog.current?.open ||
        document.querySelector(":popover-open")
      )
        return
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return
      e.preventDefault()
      const delta = e.key === "ArrowLeft" ? -1 : 1
      setShown((i) => (i + delta + count) % count)
    }
    window.addEventListener("keydown", arrows)
    return () => window.removeEventListener("keydown", arrows)
  }, [active, count])
  const open = () => {
    dialog.current?.showModal()
    body.current?.scrollTo(0, 0)
  }
  const close = () => dialog.current?.close()
  const chooseLabel = chosen ? (
    <>
      <Check size={17} aria-hidden />
      Вы выбрали эту
    </>
  ) : (
    "Выбрать эту концепцию"
  )
  const gallery = { slides, shown, onChange: setShown }

  const zoom = () => viewer.current?.showModal()
  const tools = (full: boolean) => (
    <div className={s.tools}>
      <span aria-live="polite">{current.title}</span>
      <button type="button" aria-label="Предыдущее фото" onClick={() => move(-1)}>
        <ArrowLeft aria-hidden />
      </button>
      <button type="button" aria-label="Следующее фото" onClick={() => move(1)}>
        <ArrowRight aria-hidden />
      </button>
      {!full && (
        <button type="button" aria-label="Увеличить фото" aria-haspopup="dialog" onClick={zoom}>
          <Maximize aria-hidden />
        </button>
      )}
    </div>
  )
  return (
    <article data-concept={c.slug} className={s.card} data-chosen={chosen} aria-label={c.name}>
      <div className={s.content} {...swipe}>
        <div className={s.intro}>
          <div className={s.actions}>
            <button
              type="button"
              className={s.swatches}
              aria-label="Палитра и материалы"
              onClick={open}
              aria-haspopup="dialog"
            >
              {c.palette.map((p) => (
                <span key={p.hex} style={{ backgroundColor: p.hex }} title={p.name} />
              ))}
            </button>
            <button type="button" onClick={open} className={s.details} aria-haspopup="dialog">
              Подробнее
            </button>
          </div>
          <h2 data-slot="card-title">{c.name}</h2>
        </div>
        <div className={s.gallery}>
          <Gallery {...gallery} controls={tools(false)}>
            <button
              type="button"
              className={s.backdrop}
              data-cover={c.slug}
              aria-label={`Посмотреть крупнее · ${c.name}`}
              aria-haspopup="dialog"
              onClick={zoom}
            >
              {slides.map((slide, i) => (
                <span key={slide.room} aria-hidden={i !== shown}>
                  <Photo slide={slide} large={active && i === shown} />
                </span>
              ))}
            </button>
          </Gallery>
        </div>
      </div>
      {children}
      <StepNavigation
        immersive
        current={4}
        inactive={!active}
        back={back}
        next={
          <button type="button" disabled={busy} onClick={onSelect}>
            {chooseLabel}
            <ArrowRight size={19} aria-hidden />
          </button>
        }
      />
      <dialog
        className={s.viewer}
        ref={viewer}
        aria-label="Посмотреть интерьер"
        {...swipe}
        onClick={(e) => {
          if (e.target === e.currentTarget) viewer.current?.close()
        }}
      >
        <button
          type="button"
          className={s.close}
          aria-label="Закрыть"
          onClick={() => viewer.current?.close()}
        >
          <X size={21} aria-hidden />
        </button>
        <Photo key={current.room} slide={current} large={active} />
        {tools(true)}
      </dialog>
      <dialog
        ref={dialog}
        className={s.dialog}
        aria-labelledby={titleId}
        onClick={(e) => {
          if (e.target === e.currentTarget) close()
        }}
      >
        <div className={s.panel}>
          <div className={s.bar}>
            <h3 id={titleId}>{c.name}</h3>
            <button type="button" className={s.close} aria-label="Закрыть" onClick={close}>
              <X size={21} aria-hidden />
            </button>
          </div>
          <div ref={body} className={s.body}>
            <div className={s.view}>
              <Gallery {...gallery}>
                <Collage c={current} labels={labels} large={active} />
              </Gallery>
              <div className={s.controls}>
                <span aria-live="polite">{current.title}</span>
                <button type="button" aria-pressed={labels} onClick={() => setLabels(!labels)}>
                  {labels ? "Скрыть подписи" : "Показать материалы"}
                </button>
              </div>
            </div>
            <div className={s.info}>
              <p className={s.mood}>{c.mood.join(" · ")}</p>
              <p>{c.description}</p>
              {c.why.length > 0 && (
                <div>
                  <h4>Почему мы это предложили</h4>
                  <ul className={s.why}>
                    {c.why.map((w) => (
                      <li key={w}>
                        <Check size={16} aria-hidden />
                        {w}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <div>
                <h4>Палитра</h4>
                <ul className={s.colors}>
                  {c.palette.map((p) => (
                    <li key={p.hex}>
                      <span style={{ backgroundColor: p.hex }} aria-hidden />
                      {p.name}
                      <small>{p.code}</small>
                    </li>
                  ))}
                </ul>
              </div>
              <div>
                <h4>Материалы</h4>
                <dl>
                  {MATERIALS.map(([k, l]) => (
                    <div key={k}>
                      <dt>{l}</dt>
                      <dd>{c.materials[k]}</dd>
                    </div>
                  ))}
                </dl>
              </div>
            </div>
          </div>
          <div className={s.bottom}>
            <button type="button" onClick={close} className={s.details}>
              К подборке
            </button>
            <button
              type="button"
              className={s.choose}
              disabled={busy}
              onClick={() => {
                close()
                onSelect()
              }}
            >
              {chooseLabel}
            </button>
          </div>
        </div>
      </dialog>
    </article>
  )
}
