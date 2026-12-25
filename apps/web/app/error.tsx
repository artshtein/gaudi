"use client"

import { useEffect } from "react"

import { DeadEnd } from "@/components/dead-end"
import s from "@/components/dead-end.module.css"

export default function ErrorPage({ error, reset }: { error: Error; reset: () => void }) {
  useEffect(() => console.error(error), [error])
  return (
    <DeadEnd
      title="Страница не открылась"
      text="Сбой на нашей стороне. Сохранённые ответы и планы не пропали. Попробуйте открыть страницу ещё раз."
    >
      <button type="button" className={s.main} onClick={reset}>
        Попробовать снова
      </button>
      {/* обычная ссылка: после сбоя страницу надо собрать заново, а не перейти внутри неё */}
      <a href="/app" className={s.quiet}>
        Мои проекты
      </a>
    </DeadEnd>
  )
}
