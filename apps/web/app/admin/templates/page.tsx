"use client"

import Link from "next/link"
import { useState } from "react"
import { toast } from "sonner"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { Button, buttonVariants } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { NativeSelect } from "@/components/ui/native-select"
import {
  CITY,
  useAdminTemplates,
  useCreateTemplate,
  usePatchTemplate,
} from "@/features/admin/model/hooks"
import { errorMessage, type Schemas } from "@/lib/http"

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
  const set =
    (k: keyof typeof EMPTY) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
      setF({ ...f, [k]: e.target.value })

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Новый шаблон</CardTitle>
        <p className="text-sm text-muted-foreground">
          Создайте проект, загрузите план ЖК, обведите его в редакторе и вставьте сюда id проекта.
          Подложка в шаблон не попадает.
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
            <NativeSelect id="t-city" value={f.city} onChange={set("city")}>
              {Object.entries(CITY).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </NativeSelect>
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
        <ul className="divide-y rounded-xl border">
          {q.data.map((t) => (
            <li
              key={t.id}
              data-template={t.complex_name}
              className="flex flex-wrap items-center gap-3 p-3 text-sm"
            >
              <div className="min-w-0 flex-1">
                <p className="font-medium">
                  {t.complex_name}
                  {t.building ? `, ${t.building}` : ""}
                  {t.is_demo && <span className="text-muted-foreground"> (демо)</span>}
                </p>
                <p className="text-muted-foreground">
                  {t.developer} · {CITY[t.city]} ·{" "}
                  {t.rooms_count === 0 ? "студия" : `${t.rooms_count}-комн.`} ·{" "}
                  {t.area_m2.toLocaleString("ru-RU")} м²{t.series ? ` · ${t.series}` : ""}
                </p>
              </div>
              <Link
                href={`/admin/templates/${t.id}/plan`}
                className={buttonVariants({ size: "sm", variant: "outline" })}
              >
                Править план
              </Link>
              <span className={t.published ? "" : "text-muted-foreground"}>
                {t.published ? "Опубликован" : "Скрыт"}
              </span>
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
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
