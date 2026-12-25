"use client"

import { ArrowLeft, ArrowRight } from "lucide-react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { use, useEffect, useRef, useState } from "react"
import { toast } from "sonner"

import { StepNavigation } from "@/components/step-navigation"
import step from "@/components/project-step.module.css"
import { ErrorState, LoadingState } from "@/components/screen-states"
import { ConflictCard } from "@/features/tz/components/conflict-card"
import { Notes } from "@/features/tz/components/notes"
import { useConfirmTz, useResolve, useTz } from "@/features/tz/model/hooks"
import styles from "@/features/tz/components/tz.module.css"
import { track } from "@/features/projects/model/hooks"
import { ApiError, errorMessage } from "@/lib/http"

const REDIRECT: Record<string, string> = { brief_not_done: "brief", plan_not_confirmed: "plan" }

export default function TzPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const tz = useTz(id)
  const resolve = useResolve(id)
  const confirm = useConfirmTz(id)
  const [editing, setEditing] = useState(false)
  const redirect = tz.error instanceof ApiError ? REDIRECT[tz.error.code] : undefined

  useEffect(() => {
    if (redirect) router.replace(`/app/p/${id}/${redirect}`)
  }, [redirect, id, router])

  const shown = useRef(new Set<string>())
  useEffect(() => {
    for (const c of tz.data?.conflicts ?? []) {
      if (c.chosen || shown.current.has(c.id)) continue
      shown.current.add(c.id)
      track("conflict_shown", { rule: c.id }, id)
    }
  }, [tz.data, id])

  if (tz.isPending || redirect) return <LoadingState />
  if (tz.isError)
    return <ErrorState message={errorMessage(tz.error)} onRetry={() => tz.refetch()} />
  const t = tz.data
  const left = t.unresolved.length

  return (
    <section className={step.step}>
      <div className={step.intro}>
        <h2 className={step.title}>Техническое задание</h2>
        <p className={step.description}>
          Проверьте, всё ли мы учли. Ответы можно изменить в каждом разделе.
        </p>
        {t.confirmed ? (
          <span className={styles.status}>Задание подтверждено</span>
        ) : (
          left > 0 && (
            <span className={styles.status} role="status">
              Осталось уточнить {left} {left === 1 ? "пункт" : left < 5 ? "пункта" : "пунктов"}
            </span>
          )
        )}
        {editing && (
          <span className={styles.status} role="status">
            Сохраните или отмените правку пожеланий, чтобы идти дальше
          </span>
        )}
      </div>

      <div className={step.body}>
        {t.conflicts.length > 0 && (
          <div className={styles.conflicts}>
            <h3 className={styles.heading}>Что не сходится с квартирой</h3>
            {t.conflicts.map((c) => (
              <ConflictCard
                key={c.id}
                c={c}
                disabled={resolve.isPending}
                onPick={(option_id) =>
                  resolve.mutate(
                    { conflict_id: c.id, option_id },
                    {
                      onSuccess: () =>
                        track("conflict_resolved", { rule: c.id, option: option_id }, id),
                      onError: (e) => toast.error(errorMessage(e)),
                    },
                  )
                }
              />
            ))}
          </div>
        )}

        {t.sections.map((s) => (
          <section className={styles.section} key={s.id} data-section={s.id}>
            <div className={styles.row}>
              <h3 className={styles.heading}>{s.title}</h3>
              {s.edit_block && (
                <Link
                  href={`/app/p/${id}/brief?b=${s.edit_block}`}
                  className={step.link}
                  aria-label={`Изменить: ${s.title}`}
                >
                  Изменить
                </Link>
              )}
            </div>

            {s.id === "notes" ? (
              <Notes
                projectId={id}
                notes={t.notes}
                disabled={confirm.isPending}
                onEditing={setEditing}
              />
            ) : (
              <ul className={styles.details}>
                {s.items.map((i) => (
                  <li key={i}>{i}</li>
                ))}
              </ul>
            )}
          </section>
        ))}
      </div>

      <StepNavigation
        current={3}
        back={
          <button
            type="button"

            disabled={resolve.isPending || confirm.isPending}
            onClick={() => router.push(`/app/p/${id}/brief?b=last`)}
          >
            <ArrowLeft size={17} aria-hidden /> Назад
          </button>
        }
        next={
          t.confirmed ? (
            <button
              type="button"

              disabled={editing}
              onClick={() => router.push(`/app/p/${id}/concepts`)}
            >
              К концепциям
              <ArrowRight size={19} aria-hidden />
            </button>
          ) : (
            <button
              type="button"

              disabled={left > 0 || editing || resolve.isPending || confirm.isPending}
              onClick={() =>
                confirm.mutate(undefined, {
                  onSuccess: () => router.push(`/app/p/${id}/concepts`),
                  onError: (e) => toast.error(errorMessage(e)),
                })
              }
            >
              ТЗ верное
              <ArrowRight size={19} aria-hidden />
            </button>
          )
        }
      />
    </section>
  )
}
