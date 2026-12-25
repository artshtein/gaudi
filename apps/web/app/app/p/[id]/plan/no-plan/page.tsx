"use client"

import { ArrowRight } from "lucide-react"
import { useRouter } from "next/navigation"
import { use, useState } from "react"

import { useManualPlan, useMeasurerRequest, usePlan } from "@/features/plan/model/hooks"
import { errorMessage } from "@/lib/http"

import frame from "../choice.module.css"
import { PlanLink, PlanNext } from "../plan-link"
import s from "./measure.module.css"

const GUIDE = [
  [
    "Что понадобится",
    "Лазерная рулетка (от 1 500 ₽ в строительном магазине), лист бумаги и карандаш.",
  ],
  [
    "Нарисуйте схему",
    "Обойдите квартиру по часовой стрелке и нарисуйте контур каждой комнаты от руки, без масштаба.",
  ],
  [
    "Измерьте стены",
    "Длину каждой стены от угла до угла, на высоте около метра. Пишите в миллиметрах прямо на схеме.",
  ],
  [
    "Окна и двери",
    "Ширину проёма, расстояние от угла, высоту. Для окна ещё высоту подоконника от пола.",
  ],
  ["Высота потолка", "В двух-трёх местах: от пола до потолка."],
  [
    "Что не забыть",
    "Стояки воды и канализации, вентиляционные шахты, электрощит, радиаторы. Отметьте их на схеме.",
  ],
  [
    "Дальше",
    "Сфотографируйте схему сверху при хорошем свете и загрузите её. Или нарисуйте план в нашем редакторе по своим размерам.",
  ],
]

export default function NoPlanPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const plan = usePlan(id)
  const manual = useManualPlan(id)
  const req = useMeasurerRequest(id)
  const [form, setForm] = useState({ phone: "", address: "", preferred_time: "", comment: "" })

  return (
    <section className={frame.choice}>
      <div className={frame.copy}>
        <h2>Как обмерить квартиру самому</h2>
        <details className={s.guide}>
          <summary>Пошаговая инструкция</summary>
          <ol>
            {GUIDE.map(([title, text]) => (
              <li key={title}>
                <strong>{title}</strong>
                {text}
              </li>
            ))}
          </ol>
        </details>
        <div className={s.actions}>
          <PlanLink className={frame.link} href={`/app/p/${id}/plan/upload`}>
            Загрузить фото схемы
          </PlanLink>
          <button
            type="button"
            className={frame.link}
            disabled={manual.isPending}
            onClick={() =>
              manual.mutate(false, { onSuccess: () => router.push(`/app/p/${id}/plan/review`) })
            }
          >
            Нарисовать план самому
          </button>
        </div>
        {manual.error && <p role="alert">{errorMessage(manual.error)}</p>}
      </div>
      <div className={frame.panel}>
        <h3 className={s.title}>Вызвать обмерщика</h3>
        {plan.data?.measurer_request || req.isSuccess ? (
          <div className={s.sent} role="status">
            <p>
              Заявка принята. Мы позвоним, чтобы договориться о времени. Пока можно заполнить
              анкету.
            </p>
            <PlanNext>
              <button
                type="button"

                onClick={() => router.push(`/app/p/${id}/brief`)}
              >
                Перейти к анкете
                <ArrowRight size={19} aria-hidden />
              </button>
            </PlanNext>
          </div>
        ) : (
          <form
            className={`${frame.fields} ${s.form}`}
            onSubmit={(e) => {
              e.preventDefault()
              req.mutate({
                phone: form.phone,
                address: form.address,
                preferred_time: form.preferred_time || null,
                comment: form.comment || null,
              })
            }}
          >
            <div>
              <label htmlFor="phone">Телефон</label>
              <input
                id="phone"
                type="tel"
                autoComplete="tel"
                required
                minLength={6}
                maxLength={40}
                value={form.phone}
                onChange={(e) => setForm({ ...form, phone: e.target.value })}
              />
            </div>
            <div>
              <label htmlFor="address">Адрес квартиры</label>
              <input
                id="address"
                autoComplete="street-address"
                required
                minLength={3}
                maxLength={300}
                value={form.address}
                onChange={(e) => setForm({ ...form, address: e.target.value })}
              />
            </div>
            <div>
              <label htmlFor="time">Когда удобно</label>
              <input
                id="time"
                maxLength={120}
                placeholder="Например, будни после 18:00"
                value={form.preferred_time}
                onChange={(e) => setForm({ ...form, preferred_time: e.target.value })}
              />
            </div>
            <div>
              <label htmlFor="comment">Комментарий</label>
              <input
                id="comment"
                maxLength={1000}
                value={form.comment}
                onChange={(e) => setForm({ ...form, comment: e.target.value })}
              />
            </div>

            {req.error && <p role="alert">{errorMessage(req.error)}</p>}
            <button className={frame.action} type="submit" disabled={req.isPending}>
              {req.isPending ? "Отправляем…" : "Отправить заявку"}
            </button>
          </form>
        )}
      </div>
    </section>
  )
}
