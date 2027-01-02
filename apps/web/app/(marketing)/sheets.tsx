"use client"

import { X } from "lucide-react"
import { MorphIcon } from "morphicons/react"
import Image from "next/image"
import { useRef, useState, type ReactNode, type RefObject } from "react"

import { PRICE } from "@/lib/terms"

import s from "./landing.module.css"
import q from "./questions.module.css"

const sheets = [
  [
    "a-05-mebel",
    "Расстановка мебели",
    "Размеры на плане помогут выбрать шкафы, кровать и кухонный гарнитур.",
  ],
  [
    "a-16-svet",
    "Освещение",
    "Где разместить светильники и на каком расстоянии от стен сделать выводы.",
  ],
  [
    "a-20-razvertki",
    "Отделка стен",
    "Как разложить плитку в ванной и где оставить место для сантехники.",
  ],
]

const questions = [
  [
    "Сколько стоит дизайн-проект?",
    `Проект квартиры стоит ${PRICE}. В него входят планировка, подбор цветов и материалов, рабочие чертежи и варианты мебели в трёх ценовых категориях.`,
  ],
  [
    "Что делать, если нет плана квартиры?",
    "Выберите «У меня нет плана». Там можно открыть инструкцию по обмеру, нарисовать план по своим размерам или оставить заявку на обмер.",
  ],
  [
    "Можно ли изменить свои ответы?",
    "Да. До отправки заказа можно вернуться к анкете и исправить ответы. Затем ещё раз проверьте задание и выберите концепцию.",
  ],
  [
    "Будут ли в проекте фотографии интерьера?",
    "Гостиная на сайте иллюстрирует этапы ремонта. Для вашей квартиры мы подготовим планировку, палитру, подборку материалов и чертежи. Фотореалистичные изображения в комплект не входят.",
  ],
]

function Drawing({ file, name }: { file: string; name: string }) {
  return (
    <span className={s.drawing} data-file={file}>
      <Image src={`/landing/${file}.webp`} alt={name} unoptimized width={1820} height={1287} />
    </span>
  )
}

function SheetPreview({
  file,
  name,
  description,
}: {
  file: string
  name: string
  description: string
}) {
  const frame = useRef<HTMLDivElement>(null)
  const [zoom, setZoom] = useState(false)
  const drag = useRef<{ x: number; y: number; left: number; top: number } | null>(null)

  function toggle(x = 0.28, y = 0.35) {
    setZoom(!zoom)
    requestAnimationFrame(() => {
      const el = frame.current
      if (!el) return
      el.scrollLeft = x * el.scrollWidth - el.clientWidth / 2
      el.scrollTop = y * el.scrollHeight - el.clientHeight / 2
    })
  }
  return (
    <>
      <div
        ref={frame}
        data-zoom={zoom}
        data-file={file}
        className={s.viewport}
        role="region"
        aria-label={name}
        tabIndex={zoom ? 0 : -1}
        onClick={(event) => {
          if (zoom) return
          const rect = event.currentTarget.getBoundingClientRect()
          toggle((event.clientX - rect.left) / rect.width, (event.clientY - rect.top) / rect.height)
        }}
        onPointerDown={(event) => {
          if (!zoom || event.pointerType !== "mouse") return
          const el = event.currentTarget
          el.setPointerCapture(event.pointerId)
          drag.current = {
            x: event.clientX,
            y: event.clientY,
            left: el.scrollLeft,
            top: el.scrollTop,
          }
        }}
        onPointerMove={(event) => {
          const start = drag.current
          if (!start) return
          event.currentTarget.scrollTo(
            start.left + start.x - event.clientX,
            start.top + start.y - event.clientY,
          )
        }}
        onLostPointerCapture={() => {
          drag.current = null
        }}
      >
        <Drawing file={file} name={`Пример чертежа. ${name}`} />
      </div>
      <div className={s.caption}>
        <p aria-live="polite">{description}</p>
        <button aria-pressed={zoom} onClick={() => toggle()}>
          {zoom ? "Весь лист" : "Увеличить"}
        </button>
        <a href={`/landing/${file}.webp`} target="_blank" rel="noopener">
          Открыть чертёж
        </a>
      </div>
    </>
  )
}

export function Questions({
  dialogRef,
  firstOpen,
}: {
  dialogRef: RefObject<HTMLDialogElement | null>
  firstOpen?: number
}) {
  const [selected, setSelected] = useState<number | null>()
  const active = selected === undefined ? firstOpen : selected
  return (
    <dialog
      ref={dialogRef}
      className={`${s.dialog} ${q.questions}`}
      aria-labelledby="questions-title"
      onClose={() => setSelected(undefined)}
      onClick={(event) => {
        if (event.target === event.currentTarget) event.currentTarget.close()
      }}
    >
      <div className={q.list}>
        <div className={q.heading}>
          <h2 id="questions-title">Частые вопросы</h2>
          <form method="dialog">
            <button aria-label="Закрыть">
              <X size={21} />
            </button>
          </form>
        </div>
        {questions.map(([question, answer], i) => {
          const expanded = active === i
          return (
            <div className={q.entry} key={question}>
              <h3>
                <button
                  aria-expanded={expanded}
                  aria-controls={`answer-${i}`}
                  onClick={() => setSelected(expanded ? null : i)}
                >
                  {question}
                  <MorphIcon
                    size={21}
                    icon={expanded ? "M5 12H19" : "M5 12H19M12 5V19"}
                    spring="smooth"
                    reducedMotion="user"
                  />
                </button>
              </h3>
              <div id={`answer-${i}`} className={q.answer} inert={!expanded}>
                <div>
                  <p>{answer}</p>
                </div>
              </div>
            </div>
          )
        })}
      </div>
    </dialog>
  )
}

export function Sheets({ children, hidden }: { children: ReactNode; hidden: boolean }) {
  const selected = useRef<HTMLButtonElement | null>(null)
  const closeButton = useRef<HTMLButtonElement>(null)
  const [active, setActive] = useState(0)
  const [open, setOpen] = useState(false)
  const [file, name, description] = sheets[active]
  function close() {
    setOpen(false)
    requestAnimationFrame(() => selected.current?.focus({ preventScroll: true }))
  }
  function choose(i: number) {
    if (open && i === active) {
      close()
      return
    }
    setActive(i)
    setOpen(true)
    if (window.matchMedia("(max-width: 1000px)").matches)
      requestAnimationFrame(() => closeButton.current?.focus({ preventScroll: true }))
  }
  return (
    <div
      id="result"
      className={s.result}
      hidden={hidden}
      data-open={open}
      onKeyDown={(e) => {
        if (e.key === "Escape" && open) close()
      }}
    >
      {/* Превращаем яркость бумаги в прозрачность только в превью. */}
      <svg
        style={{ position: "absolute" }}
        width="0"
        height="0"
        aria-hidden="true"
        focusable="false"
      >
        <defs>
          <filter id="drawing-ink" colorInterpolationFilters="sRGB">
            <feColorMatrix
              type="matrix"
              values="0 0 0 0 1
                      0 0 0 0 0.98
                      0 0 0 0 0.94
                      -0.64 -0.85 -0.54 0 2.03"
            />
          </filter>
        </defs>
      </svg>
      <div className={`${s.project} ${s.glass}`}>
        <h2>Что вы получите</h2>
        <p>
          Около 30 листов А3 в одном PDF. Скачайте проект в личном кабинете и передайте чертежи
          бригаде.
        </p>
        <div className={s.choices}>
          {sheets.map(([id, label], i) => (
            <button
              key={id}
              ref={active === i ? selected : null}
              aria-controls="sheet-preview"
              aria-expanded={open && i === active}
              onClick={() => choose(i)}
            >
              <Drawing file={id} name="" />
              {label}
            </button>
          ))}
        </div>
        <div className={s.actions}>
          {children}
          <span>{PRICE}</span>
        </div>
      </div>
      <section id="sheet-preview" className={s.viewer} aria-label="Пример проекта" inert={!open}>
        <button className={s.close} aria-label="Свернуть чертёж" ref={closeButton} onClick={close}>
          <X size={21} />
        </button>
        <h3>{name}</h3>
        <div className={s.switcher}>
          {sheets.map(([id, label], i) => (
            <button
              key={id}
              aria-label={label}
              aria-pressed={i === active}
              onClick={() => setActive(i)}
            >
              <span>{label}</span>
              <span className={s.compactLabel}>{["Мебель", "Освещение", "Стены"][i]}</span>
            </button>
          ))}
        </div>
        <SheetPreview key={file} file={file} name={name} description={description} />
      </section>
    </div>
  )
}
