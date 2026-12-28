"use client"

import Link from "next/link"
import { useState } from "react"
import { toast } from "sonner"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { Button, buttonVariants } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select } from "@/components/ui/select"
import {
  CITY,
  useAdminTemplates,
  useCreateTemplate,
  usePatchTemplate,
} from "@/features/admin/model/hooks"
import { errorMessage, type Schemas } from "@/lib/http"

import s from "../admin.module.css"
import { ItemTitle, Records, Status } from "../records"

const EMPTY = {
  source_project_id: "",
  city: "spb",
  developer: "",
  complex_name: "",
  building: "",
  series: "",
}

function NewTemplate() {
  const [f, setF] = useState(EMPTY)
  const create = useCreateTemplate()
  const set = (k: keyof typeof EMPTY) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setF({ ...f, [k]: e.target.value })

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Новый шаблон</CardTitle>
        <p className="text-sm text-muted-foreground">
          Укажите ID проекта с готовым планом. Подложка в шаблон не попадёт.
        </p>
      </CardHeader>
      <CardContent>
        <form
          className="grid gap-3 sm:grid-cols-3"
          onSubmit={(e) => {
            e.preventDefault()
            create.mutate(
              {
                ...f,
                city: f.city as Schemas["AdminTemplateIn"]["city"],
                building: f.building || null,
                series: f.series || null,
              },
              {
                onSuccess: () => {
                  toast.success("Шаблон создан, он пока скрыт")
                  setF(EMPTY)
                },
                onError: (e) => toast.error(errorMessage(e)),
              },
            )
          }}
        >
          <div className="space-y-1 sm:col-span-3">
            <Label htmlFor="t-project">Id проекта с планом</Label>
            <Input
              id="t-project"
              required
              value={f.source_project_id}
              onChange={set("source_project_id")}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="t-city">Город</Label>
            <Select
              id="t-city"
              value={f.city}
              onValueChange={(city) => setF({ ...f, city })}
              items={Object.entries(CITY).map(([value, label]) => ({ value, label }))}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="t-dev">Застройщик</Label>
            <Input id="t-dev" required value={f.developer} onChange={set("developer")} />
          </div>
          <div className="space-y-1">
            <Label htmlFor="t-zhk">ЖК</Label>
            <Input id="t-zhk" required value={f.complex_name} onChange={set("complex_name")} />
          </div>
          <div className="space-y-1">
            <Label htmlFor="t-building">Корпус</Label>
            <Input id="t-building" value={f.building} onChange={set("building")} />
          </div>
          <div className="space-y-1">
            <Label htmlFor="t-series">Серия</Label>
            <Input id="t-series" value={f.series} onChange={set("series")} />
          </div>
          <div className="flex items-end">
            <Button type="submit" disabled={create.isPending}>
              Создать
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  )
}

export default function AdminTemplates() {
  const q = useAdminTemplates()
  const patch = usePatchTemplate()

  return (
    <section className="space-y-4">
      <h1 className="text-xl font-medium">Шаблоны ЖК</h1>
      <NewTemplate />
      {q.isPending ? (
        <LoadingState rows={3} />
      ) : q.isError ? (
        <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
      ) : q.data.length === 0 ? (
        <EmptyState title="Шаблонов нет" text="Создайте первый из плана проекта." />
      ) : (
        <Records kind="templates" columns={["Жилой комплекс", "Планировка", "Статус", "Действия"]}>
          {q.data.map((t) => (
            <li key={t.id} data-template={t.complex_name}>
              <ItemTitle
                description={
                  <>
                    {t.developer} · {CITY[t.city]}
                  </>
                }
              >
                {t.complex_name}
                {t.building ? `, ${t.building}` : ""}
                {t.is_demo && <span className="text-muted-foreground"> (демо)</span>}
              </ItemTitle>
              <ItemTitle description={t.series}>
                {t.rooms_count === 0 ? "Студия" : `${t.rooms_count}-комн.`} ·{" "}
                {t.area_m2.toLocaleString("ru-RU")} м²
              </ItemTitle>
              <Status value={t.published ? "published" : "hidden"}>
                {t.published ? "Опубликован" : "Скрыт"}
              </Status>
              <div className={s.tools}>
                <Link
                  href={`/admin/templates/${t.id}/plan`}
                  className={buttonVariants({ size: "sm", variant: "outline" })}
                >
                  Править план
                </Link>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={patch.isPending}
                  onClick={() =>
                    patch.mutate(
                      { id: t.id, published: !t.published },
                      { onError: (e) => toast.error(errorMessage(e)) },
                    )
                  }
                >
                  {t.published ? "Снять с публикации" : "Опубликовать"}
                </Button>
              </div>
            </li>
          ))}
        </Records>
      )}
    </section>
  )
}
