import type { Metadata } from "next"
import Link from "next/link"

import { DeadEnd } from "@/components/dead-end"
import s from "@/components/dead-end.module.css"

export const metadata: Metadata = { title: "Страница не найдена, gAudI" }

export default function NotFound() {
  return (
    <DeadEnd
      title="Такой страницы нет"
      text="Возможно, в адресе опечатка или страницу убрали. Ваши проекты на месте."
    >
      <Link href="/app" className={s.main}>
        Мои проекты
      </Link>
      <Link href="/" className={s.quiet}>
        На главную
      </Link>
    </DeadEnd>
  )
}
