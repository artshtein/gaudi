"use client"

import { ArrowLeft, ArrowRight } from "lucide-react"
import Image from "next/image"
import { useEffect, useRef, useState } from "react"

import s from "./welcome.module.css"

// Промо-ролик на 15-30 секунд (SPEC 5.1). Когда появится, укажите путь к файлу в public:
// он встанет на место картинки первого шага. Пока ролика нет, показываем картинку.
const PROMO_VIDEO: string | null = null

type Step = { title: string; text: string; points?: string[]; image: string; sheet?: boolean }

// Факты сверены с лендингом и SPEC. Новые обещания сначала должны появиться там.
const STEPS: Step[] = [
  {
    title: "Кто мы",
    text: "Gaudi готовит дизайн-проекты квартир. Вы присылаете план и рассказываете, как живёте. Сервис расставляет мебель и собирает чертежи, а дизайнер команды их проверяет.",
    image: "/landing/drawing.webp",
  },
  {
    title: "Что вы получите",
    text: "Около 30 листов А3 в одном PDF. Их можно передать бригаде.",
    points: [
      "План с мебелью и размерами",
      "Схемы света и розеток",
      "Отделка стен и пола",
      "Мебель в трёх ценовых категориях",
    ],
    image: "/landing/a-05-mebel.webp",
    sheet: true,
  },
  {
    title: "Что от вас нужно",
    text: "Чтобы подготовить проект, попросим у вас три вещи.",
    points: [
      "План квартиры: PDF, фото или планировка вашего ЖК. Если плана нет, подскажем, как снять размеры.",
      "Ответы на вопросы о том, как вы живёте. Анкету можно продолжить позже.",
      "Выбор одной из трёх концепций интерьера.",
    ],
    image: "/landing/plan.webp",
  },
]

export function Welcome({ onDone }: { onDone: () => void }) {
  const [index, setIndex] = useState(0)
  const title = useRef<HTMLHeadingElement>(null)
  const moved = useRef(false)
  const step = STEPS[index]
  const last = index === STEPS.length - 1

  // Новый шаг начинается с заголовка и для клавиатуры, и для программы чтения с экрана.
  useEffect(() => {
    if (moved.current) title.current?.focus()
  }, [index])

  function go(next: number) {
    moved.current = true
    setIndex(next)
  }

  return (
    <section className={s.welcome} aria-labelledby="welcome-title">
      <div className={s.media} data-sheet={step.sheet} key={step.image}>
        {index === 0 && PROMO_VIDEO ? (
          <video src={PROMO_VIDEO} poster={step.image} controls playsInline preload="none" />
        ) : (
          <Image src={step.image} alt="" fill priority unoptimized />
        )}
      </div>
      <div className={s.content}>
        <div className={s.text} key={index}>
          <p className={s.count}>
            {index + 1} из {STEPS.length}
          </p>
          <h1 id="welcome-title" ref={title} tabIndex={-1}>
            {step.title}
          </h1>
          <p className={s.lead}>{step.text}</p>
          {step.points && (
            <ul>
              {step.points.map((point) => (
                <li key={point}>{point}</li>
              ))}
            </ul>
          )}
        </div>
        <div className={s.actions}>
          <button
            type="button"
            className={s.next}
            onClick={() => (last ? onDone() : go(index + 1))}
          >
            {last ? "Создать проект" : "Дальше"}
            <ArrowRight size={19} aria-hidden />
          </button>
          {index > 0 && (
            <button type="button" className={s.link} onClick={() => go(index - 1)}>
              <ArrowLeft size={17} aria-hidden /> Назад
            </button>
          )}
          {!last && (
            <button type="button" className={s.link} onClick={onDone}>
              Пропустить
            </button>
          )}
        </div>
      </div>
    </section>
  )
}
