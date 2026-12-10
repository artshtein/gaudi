"use client"

import { useRouter } from "next/navigation"
import { use, useState } from "react"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { NativeSelect } from "@/components/ui/native-select"
import { PlanPreview } from "@/features/editor/components/plan-svg"
import { normalize } from "@/features/editor/geometry"
import { useFromTemplate, useTemplates } from "@/features/plan/model/hooks"
import { useProject } from "@/features/projects/model/hooks"
import { CITY_LABELS } from "@/features/projects/model/routes"
import { errorMessage } from "@/lib/http"

export default function TemplatesPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const project = useProject(id)
  const [city, setCity] = useState<string>("")
  const [q, setQ] = useState("")
  const [rooms, setRooms] = useState<string>("")
  const effectiveCity = city || (project.data?.city !== "other" ? project.data?.city : "") || ""
  const list = useTemplates({ city: effectiveCity, q, rooms: rooms ? Number(rooms) : undefined })
  const pick = useFromTemplate(id)

  return (
    <section className="space-y-4">
      <h2 className="text-xl font-medium">Найдите свою планировку</h2>
      <div className="grid gap-2 sm:grid-cols-[1fr_180px_160px]">
        <Input
          placeholder="ЖК, застройщик"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          aria-label="Поиск"
        />
        <NativeSelect
          aria-label="Город"
          value={effectiveCity}
          onChange={(e) => setCity(e.target.value)}
        >
          <option value="">Все города</option>
          <option value="moscow">{CITY_LABELS.moscow}</option>
          <option value="spb">{CITY_LABELS.spb}</option>
        </NativeSelect>
        <NativeSelect aria-label="Комнат" value={rooms} onChange={(e) => setRooms(e.target.value)}>
          <option value="">Любое число комнат</option>
          <option value="1">1 комната или студия</option>
          <option value="2">2 комнаты</option>
          <option value="3">3 комнаты</option>
          <option value="4">4 и больше</option>
        </NativeSelect>
      </div>
      {list.isPending ? (
        <LoadingState />
      ) : list.isError ? (
        <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} />
      ) : !list.data.length ? (
        <EmptyState
          title="Ничего не нашли"
          text="Попробуйте убрать фильтры или загрузите свой план."
        />
      ) : (
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {list.data.map((t) => (
            <li key={t.id}>
              <Card className="h-full">
                <CardHeader>
                  <CardTitle className="text-base">{t.complex_name}</CardTitle>
                  <p className="text-sm text-muted-foreground">
                    {t.developer} · {CITY_LABELS[t.city]}
                  </p>
                  {t.is_demo && (
                    <Badge variant="outline" className="w-fit">
                      Демо
                    </Badge>
                  )}
                </CardHeader>
                <CardContent>
                  <PlanPreview model={normalize(t.model)} className="aspect-[4/3] w-full" />
                  <p className="mt-2 text-sm">
                    {t.rooms_count} комн. · {t.area_m2.toFixed(1).replace(".", ",")} м²
                  </p>
                </CardContent>
                <CardFooter>
                  <Button
                    disabled={pick.isPending}
                    onClick={() =>
                      pick.mutate(t.id, {
                        onSuccess: () => router.push(`/app/p/${id}/plan/review`),
                      })
                    }
                  >
                    Это моя квартира
                  </Button>
                </CardFooter>
              </Card>
            </li>
          ))}
        </ul>
      )}
      {pick.error && <ErrorState message={errorMessage(pick.error)} />}
    </section>
  )
}
