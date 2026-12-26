import Link from "next/link"

import { GaudiMark } from "@/components/gaudi-mark"

import project from "@/app/app/new/project.module.css"
import "@/app/gaudi-fonts.css"

import s from "./dead-end.module.css"

/** Экран, дальше которого пути нет: страница не нашлась или сломалась. */
export function DeadEnd({
  title,
  text,
  children,
}: {
  title: string
  text: string
  children: React.ReactNode
}) {
  return (
    <div className={project.screen}>
      <header>
        <Link href="/" aria-label="Gaudi, на главную">
          <GaudiMark />
        </Link>
      </header>
      <main className={project.main}>
        <div className={s.copy}>
          <h1>{title}</h1>
          <p>{text}</p>
          <div className={s.actions}>{children}</div>
        </div>
      </main>
    </div>
  )
}
