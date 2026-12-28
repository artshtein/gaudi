"use client"

import { use } from "react"

import { track } from "@/features/projects/model/hooks"

import { PlanLink } from "./plan-link"
import s from "./choice.module.css"
import { Apartment, Building, Measure } from "./drawings"

const METHODS = [
  {
    id: "upload",
    href: "upload",
    title: "Загрузить план",
    text: "Подойдёт PDF от застройщика, скан или фото плана из ДДУ. Файл до 25 МБ.",
    Drawing: Apartment,
  },
  {
    id: "template",
    href: "templates",
    title: "Найти мой ЖК",
    text: "Выберите свою планировку в новостройке Москвы или Петербурга.",
    Drawing: Building,
  },
  {
    id: "no_plan",
    href: "no-plan",
    title: "У меня нет плана",
    text: "Измерьте квартиру по инструкции или оставьте заявку на обмер.",
    Drawing: Measure,
  },
] as const

export default function PlanMethodPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  return (
    <section className={s.choice}>
      <h2>Как добавим план квартиры?</h2>
      <div className={s.methods}>
        {METHODS.map(({ id: method, href, title, text, Drawing }) => (
          <PlanLink
            key={method}
            href={`/app/p/${id}/plan/${href}`}
            onClick={() => track("plan_method_selected", { method }, id)}
            className={s.method}
            data-method={href}
          >
            <Drawing />
            <div>
              <h3>{title}</h3>
              <p>{text}</p>
            </div>
          </PlanLink>
        ))}
      </div>
    </section>
  )
}
