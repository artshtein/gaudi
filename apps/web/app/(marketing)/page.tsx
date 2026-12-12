import Link from "next/link"

import { SiteHeader } from "@/components/site-header"
import { buttonVariants } from "@/components/ui/button"

// Лендинг-заглушка (SPEC 5.1). Дизайн и тексты делает фронтендер.
const BLOCKS = [
  {
    title: "Загрузите план",
    text: "PDF от застройщика, фото или выбор из библиотеки ЖК. Мы распознаём стены, окна и двери, а вы проверяете.",
  },
  {
    title: "Ответьте на вопросы",
    text: "Кто живёт в квартире, как вы готовите, где храните вещи, какой стиль нравится. Почти все ответы выбираются кнопками.",
  },
  {
    title: "Выберите концепцию",
    text: "Три подборки палитры и материалов под ваши ответы. Берёте одну, остальное делаем мы.",
  },
  {
    title: "Получите проект",
    text: "Планировка с мебелью, свет, розетки, отделка по стенам и мебель в трёх ценовых уровнях. Формат A3, понятен прорабу.",
  },
]

export default function LandingPage() {
  return (
    <>
      <SiteHeader />
      <main className="mx-auto max-w-5xl px-4 py-16">
        <h1 className="max-w-2xl text-4xl font-semibold tracking-tight">
          Дизайн-проект квартиры за 5 000 ₽
        </h1>
        <p className="mt-4 max-w-xl text-lg text-muted-foreground">
          Для новостройки и вторички. От плана до чертежей для ремонта, без поездок к дизайнеру.
        </p>
        <Link href="/auth/register" className={buttonVariants({ size: "lg", className: "mt-8" })}>
          Создать проект
        </Link>
        <section className="mt-16 grid gap-6 sm:grid-cols-2">
          {BLOCKS.map((b, i) => (
            <div key={b.title} className="rounded-xl border p-6">
              <div className="text-sm text-muted-foreground">Шаг {i + 1}</div>
              <h2 className="mt-1 text-lg font-medium">{b.title}</h2>
              <p className="mt-2 text-sm text-muted-foreground">{b.text}</p>
            </div>
          ))}
        </section>
      </main>
    </>
  )
}
