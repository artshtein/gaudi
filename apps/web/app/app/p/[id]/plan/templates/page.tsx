"use client"

import { useRouter } from "next/navigation"
import { use, useState } from "react"

import { Select } from "@/components/ui/select"
import { PlanPreview } from "@/features/editor/components/plan-svg"
import { normalize } from "@/features/editor/geometry"
import { useFromTemplate, useTemplates } from "@/features/plan/model/hooks"
import { useProject } from "@/features/projects/model/hooks"
import { CITY_LABELS } from "@/features/projects/model/routes"
import { errorMessage } from "@/lib/http"

import frame from "../choice.module.css"
import { PlanLink } from "../plan-link"
import s from "./templates.module.css"

export default function TemplatesPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const project = useProject(id)
  const [city, setCity] = useState<string>()
  const [q, setQ] = useState("")
  const [rooms, setRooms] = useState("")
  const effectiveCity = city ?? (project.data?.city === "other" ? "" : (project.data?.city ?? ""))
  const list = useTemplates({ city: effectiveCity, q, rooms: rooms ? Number(rooms) : undefined })
  const pick = useFromTemplate(id)

  return (
    <section className={frame.choice}>
      <div className={frame.copy}>
        <h2>Найдите свою планировку</h2>
        <div className={`${frame.fields} ${s.filters}`}>
          <input
            type="search"
            placeholder="ЖК, застройщик"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            aria-label="Поиск"
          />
          <Select
            aria-label="Город"
            value={effectiveCity}
            onValueChange={setCity}
            items={[
              { value: "", label: "Все города" },
              { value: "moscow", label: CITY_LABELS.moscow },
              { value: "spb", label: CITY_LABELS.spb },
            ]}
          />
          <Select
            aria-label="Комнат"
            value={rooms}
            onValueChange={setRooms}
            items={[
              { value: "", label: "Любое число комнат" },
              { value: "1", label: "1 комната или студия" },
              { value: "2", label: "2 комнаты" },
              { value: "3", label: "3 комнаты" },
              { value: "4", label: "4 и больше" },
            ]}
          />
        </div>
      </div>
      <div className={frame.panel}>
        <div className={s.results} aria-busy={list.isPending || pick.isPending}>
          {list.isPending ? (
            <p className={s.notice} role="status">
              Ищем планировки…
            </p>
          ) : list.isError ? (
            <div className={s.notice} role="alert">
              <h3>Не получилось загрузить</h3>
              <p>{errorMessage(list.error)}</p>
              <button type="button" className={frame.action} onClick={() => list.refetch()}>
                Попробовать снова
              </button>
            </div>
          ) : !list.data.length ? (
            <div className={s.notice} role="status">
              <h3>Ничего не нашли</h3>
              <p>Попробуйте убрать фильтры или загрузите свой план.</p>
              <PlanLink href={`/app/p/${id}/plan/upload`} className={frame.link}>
                Загрузить план
              </PlanLink>
            </div>
          ) : (
            <>
              {pick.error && (
                <p className={s.error} role="alert">
                  {errorMessage(pick.error)}
                </p>
              )}
              <ul className={s.list} aria-label="Планировки">
                {list.data.map((t) => (
                  <li key={t.id}>
                    <PlanPreview model={normalize(t.model)} className={s.preview} />
                    <div className={s.details}>
                      <h3>{t.complex_name}</h3>
                      <p>
                        {t.is_demo ? "Демо" : t.developer} · {CITY_LABELS[t.city]}
                      </p>
                      <p>
                        {t.rooms_count} комн. · {t.area_m2.toFixed(1).replace(".", ",")} м²
                      </p>
                    </div>
                    <button
                      type="button"
                      className={`${frame.action} ${s.pick}`}
                      disabled={pick.isPending}
                      onClick={() =>
                        pick.mutate(t.id, {
                          onSuccess: () => router.push(`/app/p/${id}/plan/review`),
                        })
                      }
                    >
                      {pick.isPending && pick.variables === t.id
                        ? "Открываем…"
                        : "Это моя квартира"}
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      </div>
    </section>
  )
}
