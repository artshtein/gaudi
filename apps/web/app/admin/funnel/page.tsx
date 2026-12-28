"use client"

import { ClipboardList, FolderOpen, FolderPlus } from "lucide-react"
import { useState } from "react"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { Select } from "@/components/ui/select"
import { fmtDuration, useFunnel } from "@/features/admin/model/hooks"
import { errorMessage } from "@/lib/http"

import styles from "./funnel.module.css"

const PERIODS = [7, 30, 90].map((days) => ({ value: String(days), label: `За ${days} дней` }))
const number = new Intl.NumberFormat("ru-RU")

function Bar({ count, total }: { count: number; total: number }) {
  return (
    <span className={styles.track} aria-hidden="true">
      <span style={{ width: `${(count / total) * 100}%` }} />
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
        <Select
          aria-label="Период"
          className="w-36"
          value={String(days)}
          onValueChange={(value) => setDays(Number(value))}
          items={PERIODS}
        />
      </div>
      {q.isPending || q.isPlaceholderData ? (
        <LoadingState rows={4} />
      ) : q.isError ? (
        <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
      ) : (
        <Funnel data={q.data} />
      )}
    </section>
  )
}

function duration(seconds: number | null) {
  if (seconds === 0) return "< 1 с"
  if (seconds !== null && seconds < 60) return `${seconds} с`
  return fmtDuration(seconds)
}

function Funnel({ data }: { data: NonNullable<ReturnType<typeof useFunnel>["data"]> }) {
  const total = data.statuses.reduce((n, s) => n + s.count, 0)
  const unfinished = data.brief_exit.reduce((n, b) => n + b.count, 0)

  if (!total) {
    return <EmptyState title="Проектов пока нет" text="Здесь появятся проекты клиентов." />
  }

  const metrics = [
    {
      label: "Все проекты",
      value: number.format(total),
      note: "Без архивных",
      icon: FolderOpen,
      tone: styles.bronze,
    },
    {
      label: "Новые проекты",
      value: number.format(data.projects),
      note: `Созданы за ${data.days} дней`,
      icon: FolderPlus,
      tone: styles.sage,
    },
    {
      label: "Незавершённые анкеты",
      value: number.format(unfinished) + (data.brief_exit_partial ? "+" : ""),
      note: "У новых проектов",
      icon: ClipboardList,
      tone: styles.caramel,
    },
  ]

  return (
    <div className={styles.dashboard}>
      <dl className={styles.metrics}>
        {metrics.map(({ label, value, note, icon: Icon, tone }) => (
          <div className={`${styles.metric} ${tone}`} key={label}>
            <dt>
              <span className={styles.icon}>
                <Icon size={20} strokeWidth={1.6} aria-hidden="true" />
              </span>
              {label}
            </dt>
            <dd className={styles.value}>{value}</dd>
            <dd className={styles.note}>{note}</dd>
          </div>
        ))}
      </dl>

      <div className={styles.reports}>
        <section className={`${styles.panel} ${styles.bronze}`}>
          <h2>Проекты по статусам</h2>
          <p>Все проекты вне архива, без фильтра по дате</p>
          <table className={styles.statuses} aria-label="Текущие статусы проектов">
            <tbody>
              {data.statuses.map((s) => (
                <tr key={s.status} data-status={s.status}>
                  <td>{s.label}</td>
                  <td>{number.format(s.count)}</td>
                  <td>
                    <Bar count={s.count} total={total} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>

        <div className={styles.period}>
          <section className={`${styles.panel} ${styles.sage}`}>
            <h2>Время на шагах</h2>
            <p>Проекты, созданные за {data.days} дней</p>
            {data.projects === 0 ? (
              <p className={styles.empty}>За этот период новых проектов нет.</p>
            ) : (
              <>
                <table className={styles.steps} aria-label="Прохождение шагов">
                  <thead>
                    <tr>
                      <th scope="col">Шаг</th>
                      <th scope="col">Начали</th>
                      <th scope="col">Прошли</th>
                      <th scope="col">Медиана</th>
                      <th scope="col">У 90 %</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.steps.map((s) => (
                      <tr key={s.title} data-step={s.title}>
                        <th scope="row">{s.title}</th>
                        <td>
                          <span aria-hidden="true">Начали</span>
                          {number.format(s.started)}
                        </td>
                        <td>
                          <span aria-hidden="true">Прошли</span>
                          {number.format(s.done)}
                        </td>
                        <td>
                          <span aria-hidden="true">Медиана</span>
                          {duration(s.median_s)}
                        </td>
                        <td>
                          <span aria-hidden="true">У 90 %</span>
                          {duration(s.p90_s)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className={styles.footnote}>
                  Считаем время по завершённым шагам. Последний столбец показывает, за какое время
                  прошли шаг в 90 % проектов.
                </p>
              </>
            )}
          </section>

          <section className={`${styles.panel} ${styles.caramel}`}>
            <h2>Где остановились в анкете</h2>
            <p>Проекты, созданные за {data.days} дней</p>
            {unfinished === 0 ? (
              <p className={styles.empty}>За этот период незавершённых анкет нет.</p>
            ) : (
              <>
                {data.brief_exit_partial && (
                  <p className={styles.footnote}>
                    В выборке только {number.format(unfinished)} проектов, которые обновляли
                    последними.
                  </p>
                )}
                <ol className={styles.blocks}>
                  {data.brief_exit.map((b) => (
                    <li key={b.block_id} data-block={b.block_id}>
                      <span>{b.title}</span>
                      <strong>{number.format(b.count)}</strong>
                      <Bar count={b.count} total={unfinished} />
                    </li>
                  ))}
                </ol>
              </>
            )}
          </section>
        </div>
      </div>
    </div>
  )
}
