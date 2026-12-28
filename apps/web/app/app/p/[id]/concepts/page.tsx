"use client"

import { ArrowDown, ArrowLeft, ArrowUp, RefreshCw } from "lucide-react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { use, useEffect, useRef, useState } from "react"
import { toast } from "sonner"

import { ErrorState, LoadingState } from "@/components/screen-states"
import { StepNavigation } from "@/components/step-navigation"
import { ConceptCard, ProjectMenu } from "@/features/concepts/components/concept-card"
import s from "@/features/concepts/components/concepts.module.css"
import { useConcepts, useMoreConcepts, useSelectConcept } from "@/features/concepts/model/hooks"
import { track } from "@/features/projects/model/hooks"
import { ApiError, errorMessage, type Schemas } from "@/lib/http"

export default function ConceptsPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const q = useConcepts(id)
  const more = useMoreConcepts(id)
  const sel = useSelectConcept(id)
  const notReady = q.error instanceof ApiError && q.error.code === "tz_not_confirmed"

  useEffect(() => {
    if (notReady) router.replace(`/app/p/${id}/tz`)
  }, [notReady, id, router])

  const round = q.data?.offered.length ? q.data.round : undefined
  const shown = useRef<number>(undefined)
  useEffect(() => {
    if (!round || shown.current === round) return
    shown.current = round
    track("concepts_shown", { round }, id)
  }, [round, id])

  const path = `/app/p/${id}`
  const menu = <ProjectMenu />
  const back = `${path}/tz`
  const refine = (
    <Link className={s.refine} href={`${path}/brief?b=b14_style`}>
      Уточнить стиль в анкете
    </Link>
  )
  const d = q.data
  const previous = d?.chosen && !d.offered.some((c) => c.slug === d.chosen_slug) && (
    <Link className={s.previous} href={`${path}/finish`}>
      Вы выбрали «{d.chosen.name}» из прошлой подборки. <u>Дальше</u>
    </Link>
  )
  if (q.isPending || notReady || q.isError || !d?.offered.length)
    return (
      <div className={s.state}>
        {menu}
        <h1>Выберите концепцию</h1>
        {q.isPending || notReady ? (
          <LoadingState rows={3} />
        ) : q.isError ? (
          <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
        ) : (
          <>
            <p>По вашим ответам пока не удалось подобрать концепции.</p>
            {previous}
            {refine}
          </>
        )}
        <StepNavigation current={4} back={<BackLink href={back} />} />
      </div>
    )
  const busy = sel.isPending || more.isPending
  const lastAction =
    d.rounds_left > 0 ? (
      <button
        type="button"
        className={s.more}
        disabled={busy}
        onClick={() =>
          more.mutate(undefined, {
            onError: (e) => toast.error(errorMessage(e)),
          })
        }
      >
        <RefreshCw size={16} aria-hidden />
        {more.isPending ? "Подбираем варианты…" : "Не нравится ни одна"}
      </button>
    ) : (
      <div className={s.end}>
        <span>Это все подходящие варианты.</span>
        {refine}
      </div>
    )

  return (
    <Collection
      key={d.round}
      data={d}
      busy={busy}
      menu={menu}
      back={back}
      previous={previous}
      lastAction={lastAction}
      select={(slug) =>
        sel.mutate(slug, {
          onSuccess: () => router.push(`${path}/finish`),
          onError: (e) => toast.error(errorMessage(e)),
        })
      }
    />
  )
}

function BackLink({ href, active = true }: { href: string; active?: boolean }) {
  return (
    <Link href={href} aria-hidden={!active} tabIndex={active ? 0 : -1}>
      <ArrowLeft size={17} aria-hidden /> Назад
    </Link>
  )
}

function Collection({
  data,
  menu,
  back,
  previous,
  lastAction,
  busy,
  select,
}: {
  data: Schemas["ConceptsOut"]
  menu: React.ReactNode
  back: string
  previous: React.ReactNode
  lastAction: React.ReactNode
  busy: boolean
  select: (slug: string) => void
}) {
  const { offered, round, chosen_slug } = data
  const [active, setActive] = useState(0)
  const list = useRef<HTMLUListElement>(null)
  const title = useRef<HTMLHeadingElement>(null)
  const go = (index: number) => {
    const target = list.current?.children[index] as HTMLElement | undefined
    target?.focus({ preventScroll: true })
    target?.scrollIntoView({ block: "start" })
  }

  useEffect(() => {
    if (round > 1) title.current?.focus({ preventScroll: true })
  }, [round])

  function trackCurrent() {
    const root = list.current
    if (!root) return
    const center = root.scrollTop + root.clientHeight / 2
    const i = Array.from(root.children).findIndex((child) => {
      const card = child as HTMLElement
      return card.offsetTop + card.offsetHeight > center
    })
    if (i >= 0) setActive(i)
  }

  useEffect(() => {
    function navigate(e: KeyboardEvent) {
      if (
        e.defaultPrevented ||
        e.altKey ||
        e.ctrlKey ||
        e.metaKey ||
        document.querySelector("dialog[open], :popover-open")
      )
        return
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        const target = active + (e.key === "ArrowDown" ? 1 : -1)
        if (!list.current?.children[target]) return
        e.preventDefault()
        go(target)
      }
    }
    window.addEventListener("keydown", navigate)
    return () => window.removeEventListener("keydown", navigate)
  }, [active])

  return (
    <div className={s.stage}>
      <div className={s.top}>
        {menu}
        <div className={s.heading}>
          <h1 ref={title} tabIndex={-1}>
            Выберите концепцию
          </h1>
          <span aria-live="polite">Подборка {round} из 3</span>
        </div>
        <div role="navigation" aria-label="Концепции" className={s.numbers}>
          {offered.map((c, i) => (
            <button
              type="button"
              key={c.slug}
              title={c.name}
              aria-label={c.name}
              aria-current={active === i ? "location" : undefined}
              data-selected={c.slug === chosen_slug}
              onClick={() => go(i)}
            >
              {String(i + 1).padStart(2, "0")}
            </button>
          ))}
        </div>
        {previous}
      </div>
      <ul
        className={s.cards}
        ref={list}
        onScroll={trackCurrent}
        aria-busy={busy}
        aria-label="Предложенные концепции"
      >
        {offered.map((c, i) => {
          const last = i === offered.length - 1
          const next = last ? 0 : i + 1
          return (
            <li key={c.slug} tabIndex={-1}>
              <ConceptCard
                c={c}
                active={i === active}
                chosen={c.slug === chosen_slug}
                busy={busy}
                onSelect={() => select(c.slug)}
                back={<BackLink href={back} active={i === active} />}
              >
                <div className={s.switcher}>
                  {offered.length > 1 && (
                    <button className={s.next} type="button" onClick={() => go(next)}>
                      {last ? (
                        <ArrowUp size={21} aria-hidden />
                      ) : (
                        <ArrowDown size={21} aria-hidden />
                      )}
                      <span>{last ? "К первой концепции" : "Следующая концепция"}</span>
                      {!last && <strong>{offered[next].name}</strong>}
                    </button>
                  )}
                  {last && lastAction}
                </div>
              </ConceptCard>
            </li>
          )
        })}
      </ul>
    </div>
  )
}
