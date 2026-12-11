"use client"

import { useRouter } from "next/navigation"
import { use, useState } from "react"

import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { useManualPlan, useMeasurerRequest, usePlan } from "@/features/plan/model/hooks"
import { errorMessage } from "@/lib/http"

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
    <section className="grid gap-6 lg:grid-cols-2">
      <div className="space-y-4">
        <h2 className="text-xl font-medium">Как обмерить квартиру самому</h2>
        <ol className="space-y-3">
          {GUIDE.map(([t, d], i) => (
            <li key={t} className="text-sm">
              <span className="font-medium">
                {i + 1}. {t}.
              </span>{" "}
              <span className="text-muted-foreground">{d}</span>
            </li>
          ))}
        </ol>
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => router.push(`/app/p/${id}/plan/upload`)}>
            Загрузить фото схемы
          </Button>
          <Button
            variant="outline"
            disabled={manual.isPending}
            onClick={() =>
              manual.mutate(false, { onSuccess: () => router.push(`/app/p/${id}/plan/review`) })
            }
          >
            Нарисовать план самому
          </Button>
        </div>
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Вызвать обмерщика</CardTitle>
        </CardHeader>
        <CardContent>
          {plan.data?.measurer_request || req.isSuccess ? (
            <Alert>
              <AlertDescription>
                Заявка принята. Мы позвоним, чтобы договориться о времени. Пока можно заполнить
                анкету.
                <Button
                  className="mt-3"
                  size="sm"
                  onClick={() => router.push(`/app/p/${id}/brief`)}
                >
                  Перейти к анкете
                </Button>
              </AlertDescription>
            </Alert>
          ) : (
            <form
              className="space-y-3"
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
              <div className="space-y-1">
                <Label htmlFor="phone">Телефон</Label>
                <Input
                  id="phone"
                  type="tel"
                  autoComplete="tel"
                  required
                  value={form.phone}
                  onChange={(e) => setForm({ ...form, phone: e.target.value })}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="address">Адрес квартиры</Label>
                <Input
                  id="address"
                  required
                  value={form.address}
                  onChange={(e) => setForm({ ...form, address: e.target.value })}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="time">Когда удобно</Label>
                <Input
                  id="time"
                  placeholder="Например, будни после 18:00"
                  value={form.preferred_time}
                  onChange={(e) => setForm({ ...form, preferred_time: e.target.value })}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="comment">Комментарий</Label>
                <Input
                  id="comment"
                  value={form.comment}
                  onChange={(e) => setForm({ ...form, comment: e.target.value })}
                />
              </div>
              {req.error && (
                <Alert variant="destructive">
                  <AlertDescription>{errorMessage(req.error)}</AlertDescription>
                </Alert>
              )}
              <Button type="submit" disabled={req.isPending}>
                Отправить заявку
              </Button>
            </form>
          )}
        </CardContent>
      </Card>
    </section>
  )
}
