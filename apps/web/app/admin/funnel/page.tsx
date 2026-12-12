"use client"

import { useState } from "react"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { NativeSelect } from "@/components/ui/native-select"
import { fmtDuration, useFunnel } from "@/features/admin/model/hooks"
import { errorMessage } from "@/lib/http"

const PERIODS = [7, 30, 90]

function Bar({ value, max }: { value: number; max: number }) {
  const w = max ? Math.round((value / max) * 100) : 0
  return (
    <span className="block h-2 w-full rounded-full bg-muted" aria-hidden>
      <span className="block h-2 rounded-full bg-foreground/70" style={{ width: `${w}%` }} />
    </span>
  )
}

export default function AdminFunnel() {
  const [days, setDays] = useState(30)
  const q = useFunnel(days)

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-medium">Воронка</h1>
        <NativeSelect
          aria-label="Период"
          className="w-48"
          value={String(days)}
          onChange={(e) => setDays(Number(e.target.value))}
        >
          {PERIODS.map((d) => (
            <option key={d} value={d}>
              За {d} дней
            </option>
          ))}
        </NativeSelect>
      </div>
      {q.isPending ? (
        <LoadingState rows={4} />
      ) : q.isError ? (
        <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
      ) : (
        <Funnel data={q.data} />
      )}
    </section>
  )
}

function Funnel({ data }: { data: NonNullable<ReturnType<typeof useFunnel>["data"]> }) {
  const total = data.statuses.reduce((n, s) => n + s.count, 0)
  const maxStatus = Math.max(0, ...data.statuses.map((s) => s.count))
  const maxExit = Math.max(0, ...data.brief_exit.map((b) => b.count))
  const abandoned = data.brief_exit.reduce((n, b) => n + b.count, 0)

  return (
    <>
      <div className="space-y-2">
        <h2 className="font-medium">
          Проекты по статусам{" "}
          <span className="font-normal text-muted-foreground">
            · все проекты сейчас, без учёта периода: {total}
          </span>
        </h2>
        {total === 0 ? (
          <EmptyState title="Проектов пока нет" text="Они появятся после регистрации клиентов." />
        ) : (
          <table className="w-full text-sm">
            <tbody>
              {data.statuses.map((s) => (
                <tr key={s.status} data-status={s.status} className="border-b last:border-0">
                  <td className="py-1.5 pr-3">{s.label}</td>
                  <td className="w-16 py-1.5 pr-3 text-right tabular-nums">{s.count}</td>
                  <td className="w-1/3 py-1.5">
                    <Bar value={s.count} max={maxStatus} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="space-y-2">
        <h2 className="font-medium">
          Время на шагах{" "}
          <span className="font-normal text-muted-foreground">
            · проекты за {data.days} дней: {data.projects}
          </span>
        </h2>
        <table className="w-full text-sm">
          <thead className="text-left text-muted-foreground">
            <tr className="border-b">
              <th className="py-1.5 pr-3 font-normal">Шаг</th>
              <th className="py-1.5 pr-3 text-right font-normal">Начали</th>
              <th className="py-1.5 pr-3 text-right font-normal">Прошли</th>
              <th className="py-1.5 pr-3 text-right font-normal">Медиана</th>
              <th className="py-1.5 text-right font-normal">У 90%</th>
            </tr>
          </thead>
          <tbody>
            {data.steps.map((s) => (
              <tr key={s.title} data-step={s.title} className="border-b last:border-0">
                <td className="py-1.5 pr-3">{s.title}</td>
                <td className="py-1.5 pr-3 text-right tabular-nums">{s.started}</td>
                <td className="py-1.5 pr-3 text-right tabular-nums">{s.done}</td>
                <td className="py-1.5 pr-3 text-right">{fmtDuration(s.median_s)}</td>
                <td className="py-1.5 text-right">{fmtDuration(s.p90_s)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="space-y-2">
        <h2 className="font-medium">
          Где бросают анкету{" "}
          <span className="font-normal text-muted-foreground">
            · не закончили: {abandoned}
            {data.brief_exit_partial && ", посчитаны последние 500"}
          </span>
        </h2>
        {abandoned === 0 ? (
          <p className="text-sm text-muted-foreground">За этот период незаконченных анкет нет.</p>
        ) : (
          <table className="w-full text-sm">
            <tbody>
              {data.brief_exit.map((b) => (
                <tr key={b.block_id} data-block={b.block_id} className="border-b last:border-0">
                  <td className="py-1.5 pr-3">{b.title}</td>
                  <td className="w-16 py-1.5 pr-3 text-right tabular-nums">{b.count}</td>
                  <td className="w-1/3 py-1.5">
                    <Bar value={b.count} max={maxExit} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  )
}
