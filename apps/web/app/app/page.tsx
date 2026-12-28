"use client"

import { Clock3, MapPin, Plus } from "lucide-react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { Suspense, useCallback, useEffect, useRef, useState } from "react"

import { ErrorState, LoadingState } from "@/components/screen-states"
import { conceptSlides, Photo } from "@/features/concepts/components/concept-card"
import { useForcedState } from "@/features/dev/model/use-forced-state"
import { useFinish } from "@/features/order/model/hooks"
import { ProjectSettings } from "@/features/projects/components/project-settings"
import { useProjects } from "@/features/projects/model/hooks"
import { CITY_LABELS, projectHref } from "@/features/projects/model/routes"
import { errorMessage, type Project, type Schemas } from "@/lib/http"

import s from "./projects.module.css"

const artwork: Record<string, string> = {
  plan: "plan",
  brief: "shell",
  tz: "drawing",
  concepts: "finish",
  finish: "room",
}

type Summary = Schemas["FinishOut"]

function NewProject() {
  return (
    <Link href="/app/new" className={s.new}>
      <Plus size={20} aria-hidden /> Новый проект
    </Link>
  )
}

function ProjectArt({ project, summary }: { project: Project; summary?: Summary }) {
  const cover = summary && conceptSlides(summary.concept)[0]
  return (
    <div
      className={s.art}
      aria-hidden="true"
      style={{ backgroundImage: `url(/landing/${artwork[project.step.key] ?? "plan"}.webp)` }}
    >
      {cover && <Photo slide={cover} key={cover.image} large />}
    </div>
  )
}

function Location({ project }: { project: Project }) {
  return (
    <p className={s.location}>
      <MapPin size={16} aria-hidden />
      {[CITY_LABELS[project.city], project.address].filter(Boolean).join(", ")}
    </p>
  )
}

function Featured({
  project,
  summary,
  alone,
}: {
  project: Project
  summary: Summary
  alone: boolean
}) {
  const cover = useRef<HTMLElement>(null)
  useEffect(() => {
    const node = cover.current!
    // Длинный заголовок и адрес должны прокручиваться вместе со страницей.
    const measure = () =>
      node.toggleAttribute("data-sticky", !alone && node.offsetHeight < window.innerHeight * 0.9)
    const observer = new ResizeObserver(measure)
    observer.observe(node)
    window.addEventListener("resize", measure)
    return () => {
      observer.disconnect()
      window.removeEventListener("resize", measure)
    }
  }, [alone])
  return (
    <article
      className={s.featured}
      ref={cover}
      data-active="true"
      data-alone={alone}
      onFocus={(event) => {
        if (event.target.matches(":focus-visible") && cover.current?.hasAttribute("data-sticky"))
          window.scrollTo({ top: 0, behavior: "instant" })
      }}
    >
      <ProjectArt project={project} summary={summary} />
      <div className={s.details}>
        <div className={s.info}>
          <span className={s.badge}>
            <Clock3 size={16} aria-hidden />В работе
          </span>
          <Location project={project} />
        </div>
        <h2>{project.title}</h2>
        <p>Команда готовит ваш проект</p>
        <div className={s.actions}>
          <Link
            href={projectHref(project)}
            className={s.priorityAction}
            aria-label={`Статус заказа · ${project.title}`}
          >
            Статус заказа
          </Link>
          {alone && <NewProject />}
          <ProjectSettings project={project} locked />
        </div>
      </div>
      <div className={s.concept}>
        <div className={s.palette} aria-hidden="true">
          {summary.concept.palette.map((color) => (
            <span key={color.hex} style={{ backgroundColor: color.hex }} />
          ))}
        </div>
        <p>{summary.concept.name}</p>
        <span>
          {summary.total_area_m2.toLocaleString("ru-RU")} м² <span aria-hidden>·</span> Шаг{" "}
          {project.step.index} из {project.step.total}
        </span>
      </div>
    </article>
  )
}

function ProjectCard({ project: p, summary }: { project: Project; summary?: Summary }) {
  const order = summary?.order
  const active = order?.stage === "preparing"
  const status = active
    ? "В работе"
    : order?.stage === "delivered"
      ? "Проект готов"
      : order?.stage === "cancelled"
        ? "Заказ отменён"
        : p.step.route === "order" && !order
          ? "Заказ оформлен"
          : p.status_label
  const action =
    order?.stage === "delivered"
      ? "Открыть проект"
      : p.step.route === "order"
        ? "Статус заказа"
        : "Продолжить"
  return (
    <article className={s.card} data-active={active}>
      <div className={s.cover}>
        <ProjectArt project={p} summary={summary} />
        <Location project={p} />
        <h3>{p.title}</h3>
      </div>
      <ProjectSettings project={p} locked={active} className={s.settings} />
      <div className={s.meta}>
        <div className={s.track} aria-hidden="true">
          {Array.from({ length: p.step.total }, (_, i) => (
            <span key={i} data-filled={i < p.step.index} />
          ))}
        </div>
        <span>
          Шаг {p.step.index} из {p.step.total}
        </span>
      </div>
      <p className={s.status}>{status}</p>
      <Link href={projectHref(p)} className={s.action} aria-label={`${action} · ${p.title}`}>
        {action}
      </Link>
    </article>
  )
}

// Стадия заказа приходит вместе с обложкой. Запрос остаётся смонтированным
// при переносе проекта из списка на первый экран.
function ProjectSummary({
  id,
  onLoad,
}: {
  id: string
  onLoad: (id: string, data?: Summary) => void
}) {
  const { data, isPending } = useFinish(id)
  useEffect(() => {
    if (!isPending) onLoad(id, data)
  }, [id, data, isPending, onLoad])
  return null
}

function ProjectSheet({ children }: { children: React.ReactNode }) {
  const sheet = useRef<HTMLElement>(null)
  const [raised, setRaised] = useState(false)
  useEffect(() => {
    const node = sheet.current!
    function update() {
      setRaised(node.getBoundingClientRect().top < window.innerHeight * 0.43)
    }
    update()
    window.addEventListener("scroll", update, { passive: true })
    window.addEventListener("resize", update)
    return () => {
      window.removeEventListener("scroll", update)
      window.removeEventListener("resize", update)
    }
  }, [])
  function toggle() {
    const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches
      ? "instant"
      : "smooth"
    if (raised) window.scrollTo({ top: 0, behavior })
    else sheet.current?.scrollIntoView({ block: "start", behavior })
  }
  return (
    <section className={s.sheet} ref={sheet} data-raised={raised} aria-labelledby="other-projects">
      <button
        type="button"
        className={s.handle}
        onClick={toggle}
        aria-label={raised ? "Вернуться к текущему проекту" : "Поднять список проектов"}
      />
      <div className={s.heading}>
        <h2 id="other-projects">Другие проекты</h2>
        <NewProject />
      </div>
      {children}
    </section>
  )
}

function ProjectList({ projects }: { projects: Project[] }) {
  const [summaries, setSummaries] = useState<Record<string, Summary | undefined>>({})
  const onLoad = useCallback((id: string, data?: Summary) => {
    setSummaries((prev) => (id in prev && prev[id] === data ? prev : { ...prev, [id]: data }))
  }, [])
  const selected = projects.filter((p) => p.step.key === "finish")
  const preparing = (p: Project) => summaries[p.id]?.order?.stage === "preparing"
  const featured = selected.find(preparing)
  const summary = featured && summaries[featured.id]
  const others = projects
    .filter((p) => p !== featured)
    .sort((a, b) => Number(preparing(b)) - Number(preparing(a)))
  const list = (
    <ul className={s.list} data-remaining={others.length}>
      {others.map((p) => (
        <li key={p.id} data-priority={preparing(p)}>
          <ProjectCard project={p} summary={summaries[p.id]} />
        </li>
      ))}
    </ul>
  )
  // Порядок ответов сервера не должен влиять на выбор главного заказа.
  const loading = selected.some(
    (p) =>
      p.step.route === "order" &&
      !(p.id in summaries) &&
      (!featured || selected.indexOf(p) < selected.indexOf(featured)),
  )
  return (
    <>
      {selected.map((p) => (
        <ProjectSummary key={p.id} id={p.id} onLoad={onLoad} />
      ))}
      {loading ? (
        <LoadingState />
      ) : featured && summary ? (
        <>
          <h1 className="sr-only">Мои проекты</h1>
          <Featured project={featured} summary={summary} alone={!others.length} />
          {others.length > 0 && <ProjectSheet>{list}</ProjectSheet>}
        </>
      ) : (
        <>
          <div className={s.heading}>
            <h1>Мои проекты</h1>
            <NewProject />
          </div>
          {list}
        </>
      )}
    </>
  )
}

function Projects() {
  const router = useRouter()
  const q = useProjects()
  const forced = useForcedState()
  const loading = forced === "loading" || (!forced && q.isPending)
  const error = forced === "error" || (!forced && q.isError)
  // После создания проекта в кэше до обновления может оставаться пустой список.
  const empty = forced === "empty" || (!loading && !error && q.isSuccess && q.data.length === 0)
  useEffect(() => {
    if (empty && !q.isFetching) router.replace("/app/new")
  }, [empty, q.isFetching, router])

  if (loading || empty) return <LoadingState />

  return (
    <section className={s.library}>
      {error ? (
        <>
          <div className={s.heading}>
            <h1>Мои проекты</h1>
            <NewProject />
          </div>
          <ErrorState
            message={q.error ? errorMessage(q.error) : "Ошибка для проверки вёрстки"}
            onRetry={() => q.refetch()}
          />
        </>
      ) : (
        <ProjectList projects={q.data ?? []} />
      )}
    </section>
  )
}

export default function ProjectsPage() {
  return (
    <Suspense fallback={<LoadingState />}>
      <Projects />
    </Suspense>
  )
}
