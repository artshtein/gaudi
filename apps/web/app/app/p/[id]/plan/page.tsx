"use client"

import { use } from "react"

import { Badge } from "@/components/ui/badge"
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { track } from "@/features/projects/model/hooks"

// Шаг 1 «План» (SPEC 5.3). Этап 0: только выбор способа, сами сценарии появятся на этапах 1-2.
const METHODS = [
  {
    id: "upload",
    title: "Загрузить план",
    text: "PDF от застройщика, скан или фото. Распознаем стены, окна и двери.",
  },
  {
    id: "template",
    title: "Найти мой ЖК",
    text: "Готовые планы популярных новостроек Москвы и Петербурга.",
  },
  {
    id: "no_plan",
    title: "Плана нет",
    text: "Подскажем, как обмерить квартиру самому, или пришлём обмерщика.",
  },
] as const

export default function PlanMethodPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  return (
    <section className="space-y-4">
      <h2 className="text-xl font-medium">Как добавим план квартиры?</h2>
      <div className="grid gap-4 sm:grid-cols-3">
        {METHODS.map((m) => (
          <Card
            key={m.id}
            role="button"
            tabIndex={0}
            aria-disabled="true"
            className="cursor-not-allowed opacity-80"
            onClick={() => track("plan_method_selected", { method: m.id }, id)}
          >
            <CardHeader>
              <CardTitle>{m.title}</CardTitle>
              <CardDescription>{m.text}</CardDescription>
              <Badge variant="outline" className="w-fit">
                Скоро
              </Badge>
            </CardHeader>
          </Card>
        ))}
      </div>
    </section>
  )
}
