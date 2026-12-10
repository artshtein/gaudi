"use client"

import Link from "next/link"
import { use } from "react"

import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { track } from "@/features/projects/model/hooks"

const METHODS = [
  {
    id: "upload",
    href: "upload",
    title: "Загрузить план",
    text: "PDF от застройщика, скан или фото. Подойдёт план из ДДУ, с сайта застройщика или Циана.",
  },
  {
    id: "template",
    href: "templates",
    title: "Найти мой ЖК",
    text: "Готовые планировки новостроек Москвы и Петербурга.",
  },
  {
    id: "no_plan",
    href: "no-plan",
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
          <Link
            key={m.id}
            href={`/app/p/${id}/plan/${m.href}`}
            onClick={() => track("plan_method_selected", { method: m.id }, id)}
            className="rounded-xl focus-visible:outline-2"
          >
            <Card className="h-full transition-colors hover:bg-muted/50">
              <CardHeader>
                <CardTitle>{m.title}</CardTitle>
                <CardDescription>{m.text}</CardDescription>
              </CardHeader>
            </Card>
          </Link>
        ))}
      </div>
    </section>
  )
}
