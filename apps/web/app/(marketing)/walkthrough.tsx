"use client"

import { ArrowDown, ArrowUp } from "lucide-react"
import { MorphIcon } from "morphicons/react"
import Image from "next/image"
import Link from "next/link"
import { useEffect, useRef, useState } from "react"

import { GaudiMark } from "@/components/gaudi-mark"
import { useMe } from "@/features/auth/model/hooks"
import { PRICE } from "@/lib/terms"

import type { AuthMode } from "../auth/auth-screen"
import { playPendant } from "./pendant"
import { paintScene } from "./scene"
import { Questions, Sheets } from "./sheets"
import s from "./landing.module.css"

const stages = [
  {
    id: "top",
    frame: "plan",
    title: "Больше чем",
    line: "дизайн-проект",
    text: `План с мебелью, свет, розетки, отделка стен и смета на 30 листах. ${PRICE} за квартиру.`,
  },
  {
    id: "process",
    frame: "shell",
    title: "Сначала",
    line: "обмеры",
    text: "Загрузите план от застройщика, сфотографируйте чертёж или найдите планировку своего ЖК. Проверьте размеры стен и проёмов.",
  },
  {
    id: "brief",
    frame: "drawing",
    title: "Расскажите",
    line: "о себе",
    text: "Нужен ли вам рабочий стол у окна? Часто ли у вас бывают гости? По ответам в анкете мы подберём планировку.",
    note: "Место для гостей",
  },
  {
    id: "style",
    frame: "finish",
    title: "Выберите",
    line: "свой стиль",
    text: "Сравните три варианта палитры и материалов. В проекте покажем, чем отделать стены и что постелить на пол.",
    note: "Песочная штукатурка",
  },
  {
    id: "furniture",
    frame: "sofa",
    title: "Всё на своих",
    line: "местах",
    text: "Покажем, где встанет мебель и сколько места останется для прохода. Подберём варианты в трёх ценовых категориях.",
    note: "Модульный диван",
  },
  { id: "project", frame: "room" },
]
const last = stages.length - 1
const frames = [...stages.map((stage) => stage.frame), "rug", "unlit", "model"]

// Одна кривая для перемещения, текста и смены освещения.
function smooth(t: number) {
  const x = Math.max(0, Math.min(1, t))
  return x * x * (3 - 2 * x)
}

function Brand({ onClick }: { onClick: () => void }) {
  return (
    <a onClick={onClick} className={s.brand} href="#top" aria-label="gAudI, в начало">
      <GaudiMark />
    </a>
  )
}

// Переход на текущем кадре. В новой вкладке обычная ссылка откроет отдельную страницу.
function openAuth(mode: AuthMode) {
  return (event: { preventDefault(): void }) => {
    event.preventDefault()
    window.history.pushState(null, "", "/auth/" + mode)
  }
}

function StartProject() {
  const { data: user } = useMe()
  return (
    <Link
      className={s.start}
      href={user ? "/app/new" : "/auth/register"}
      onNavigate={user ? undefined : openAuth("register")}
    >
      Создать проект
    </Link>
  )
}

function Navigation({
  showQuestions,
  showProject,
}: {
  showQuestions: () => void
  showProject: () => void
}) {
  const { data: user } = useMe()
  const [open, setOpen] = useState(false)
  const toggle = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const mobile = window.matchMedia("(max-width:760px)")
    function close() {
      setOpen(false)
    }
    mobile.addEventListener("change", close)
    return () => mobile.removeEventListener("change", close)
  }, [])
  return (
    <header
      className={s.header}
      onKeyDown={(e) => {
        if (e.key === "Escape" && open) {
          setOpen(false)
          toggle.current?.focus()
        }
      }}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false)
      }}
    >
      <Brand onClick={() => setOpen(false)} />

      <Link
        href={user ? "/app" : "/auth/login"}
        className={s.login}
        onNavigate={user ? undefined : openAuth("login")}
      >
        {user ? "Мои проекты" : "Войти"}
      </Link>
      <button
        className={s.menu}
        ref={toggle}
        aria-controls="navigation"
        aria-expanded={open}
        aria-label="Меню"
        onClick={() => setOpen(!open)}
      >
        <MorphIcon
          icon={open ? "M5 5L19 19M5 19L19 5" : "M3 8H21M3 16H21"}
          spring="smooth"
          reducedMotion="user"
          size={22}
        />
      </button>
      {open && <div className={s.scrim} aria-hidden="true" onClick={() => setOpen(false)} />}
      <nav
        id="navigation"
        aria-label="Главное меню"
        className={open ? `${s.nav} ${s.glass}` : s.nav}
        data-open={open}
        onClick={() => setOpen(false)}
      >
        <a href="#process">Как это работает</a>
        <a href="#project" onClick={showProject}>
          Пример проекта
        </a>
        <button aria-haspopup="dialog" onClick={showQuestions}>
          Вопросы
        </button>
      </nav>
    </header>
  )
}

export function Walkthrough({ authMode }: { authMode: AuthMode | null }) {
  const navigate = useRef<(to: number) => void>(null)
  const area = useRef<HTMLElement>(null)
  const layer = useRef<HTMLCanvasElement>(null)
  const questions = useRef<HTMLDialogElement>(null)
  const [firstOpen, setFirstOpen] = useState<number>()
  const [hidden, setHidden] = useState(false)
  function showQuestions(first?: number) {
    setFirstOpen(first)
    questions.current?.showModal()
  }
  const [index, setIndex] = useState(0)
  const [animated, setAnimated] = useState(false)
  const origin = useRef<{ scroll: number; link: HTMLAnchorElement | null } | null>(null)

  useEffect(() => {
    const root = area.current
    if (!root) return
    if (authMode) {
      const selector =
        authMode === "login"
          ? "." + s.login
          : "#" + stages[Number(root.dataset.stage)].id + " ." + s.start
      origin.current = { scroll: window.scrollY, link: root.querySelector(selector) }
    } else if (origin.current) {
      // WebKit иногда возвращает страницу к предыдущей точке привязки.
      window.scrollTo({ top: origin.current.scroll, behavior: "instant" })
      origin.current.link?.focus({ preventScroll: true })
      origin.current = null
    }
  }, [authMode])

  useEffect(() => {
    const root = area.current!
    if (process.env.NODE_ENV === "development") {
      const params = new URLSearchParams(location.search)
      const layout = params.get("layout")
      if (layout && ["list", "pins", "strip"].includes(layout)) root.dataset.layout = layout
      const level = params.get("glass")
      if (level && ["0", "1", "2", "3"].includes(level)) {
        root.removeAttribute("data-layout")
        root.dataset.glass = level
      }
    }
    const showModel = new URLSearchParams(location.search).get("view") === "model"
    const canvas = layer.current!
    const slides = Array.from(root.querySelectorAll<HTMLElement>("article"))
    const shades = root.querySelectorAll<HTMLElement>("." + s.shade)
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)")
    let disposed = false
    let frame = 0
    let loaded = false
    const light = root.querySelector<HTMLElement>("." + s.light)!
    const ctx = canvas.getContext("2d")
    let stopSwing: (() => void) | undefined
    const images = frames.map((file) => {
      const image = new window.Image()
      image.src = "/landing/" + file + ".webp"
      return image
    })
    function render() {
      frame = 0
      // Реальные границы страниц учитывают увеличение шрифта и высоту блока с чертежами.
      const y = window.scrollY
      const tops = slides.map((slide) => slide.offsetTop)
      const next = tops.findIndex((top) => top > y)
      let step = next < 0 ? last : 0
      if (next > 0) {
        const from = tops[next - 1]
        const start = Math.max(from, tops[next] - window.innerHeight)
        step = next - 1 + Math.max(0, (y - start) / (tops[next] - start))
      }
      const finished = step >= last - 0.01
      root.toggleAttribute("data-lit", finished)
      setIndex(Math.round(step))
      setAnimated(loaded && (!reduce.matches || step < 0.5))
      if (step < last - 0.5) setHidden(false)
      // Соседние кадры используют разные градиенты для контраста текста.
      const tone = (i: number) =>
        reduce.matches ? Number(Math.round(step) === i) : smooth((0.95 - Math.abs(step - i)) / 0.9)
      const cover = tone(0)
      const sketch = tone(2)
      const room = tone(last)
      const weights = [cover, 1 - cover - sketch - room, sketch, room]
      shades.forEach((shade, i) => {
        shade.style.opacity = String(weights[i])
      })
      slides.forEach((slide, i) => {
        const distance = Math.abs(i - step)
        const opacity = reduce.matches ? 1 : smooth(1 - distance / 0.57)
        slide.style.opacity = String(opacity)
      })
      root.style.setProperty("--plan-shift", 20 * Math.max(0, 1 - step) + "%")
      root.style.setProperty("--progress", String((step + 1) / stages.length))
      if (!finished || reduce.matches) {
        stopSwing?.()
        stopSwing = undefined
        light.style.transform = ""
      }
      if (loaded && (!reduce.matches || step < 0.5) && !stopSwing) {
        paintScene(canvas, images, reduce.matches ? Math.round(step) : step, showModel)
        if (finished && !reduce.matches && ctx) {
          stopSwing = playPendant(ctx, images[last], images[last + 2], light)
        }
      }
    }
    let travel = 0
    function request() {
      if (!frame && !travel) frame = requestAnimationFrame(render)
    }
    function mode() {
      render()
    }
    render()
    Promise.all(images.map((image) => image.decode()))
      .then(() => {
        if (disposed) return
        loaded = !!ctx
        mode()
      })
      .catch(() => {
        /* При ошибке загрузки оставляем статические кадры. */
      })
    // Время перехода между соседними экранами одинаково при любой высоте окна.
    // На время движения отключаем привязку, иначе браузер округляет каждое смещение.
    let direction = 0
    function stopTravel() {
      cancelAnimationFrame(travel)
      travel = 0
      root.removeAttribute("data-paging")
    }
    function go(to: number) {
      const target = slides[to]
      if (!target) return
      const from = window.scrollY
      const delta = target.offsetTop - from
      if (reduce.matches || Math.abs(delta) > window.innerHeight * 1.5) {
        stopTravel()
        target.scrollIntoView({ behavior: reduce.matches ? "instant" : "smooth" })
        return
      }
      cancelAnimationFrame(travel)
      cancelAnimationFrame(frame)
      frame = 0
      direction = Math.sign(delta)
      root.setAttribute("data-paging", "")
      const began = performance.now()
      const toModel = from === 0 || to === 0
      const duration = toModel ? 1580 : 840
      function advance(now: number) {
        const t = (now - began) / duration
        // Замедляем движение у макета, сохраняя непрерывную прокрутку.
        const progress = smooth(t)
        const position = toModel ? progress + 0.11 * Math.sin(2 * Math.PI * progress) : progress
        window.scrollTo({ top: from + delta * position, behavior: "instant" })
        // Обновляем холст в том же кадре, что и страницу.
        render()
        if (t < 1) travel = requestAnimationFrame(advance)
        else stopTravel()
      }
      travel = requestAnimationFrame(advance)
    }
    navigate.current = go
    window.addEventListener("pointerdown", stopTravel, { passive: true })
    window.addEventListener("keydown", stopTravel)
    window.addEventListener("resize", stopTravel)
    // Одиночный щелчок колеса часто короче порога CSS Scroll Snap.
    // Непрерывную прокрутку трекпадом и страницы выше окна оставляем браузеру.
    let lastWheel = -Infinity
    let paging = false
    function wheel(event: WheelEvent) {
      if (
        event.ctrlKey ||
        event.metaKey ||
        event.shiftKey ||
        event.deltaX ||
        !event.deltaY ||
        root.querySelector("dialog[open]") ||
        (event.target instanceof Element && event.target.closest("[data-zoom=true]"))
      )
        return
      const first = event.timeStamp - lastWheel > 180
      lastWheel = event.timeStamp
      if (travel && direction === Math.sign(event.deltaY)) {
        event.preventDefault()
        return
      }
      if (first) {
        paging = false
        if (travel) stopTravel()
        if (event.deltaMode === WheelEvent.DOM_DELTA_PIXEL && Math.abs(event.deltaY) < 80) return
        const current = slides.findIndex((slide) => Math.abs(slide.offsetTop - window.scrollY) < 2)
        const target = current + Math.sign(event.deltaY)
        if (
          !slides[current] ||
          !slides[target] ||
          slides[current].offsetHeight > window.innerHeight + 1
        )
          return
        paging = true
        go(target)
      }
      if (paging) event.preventDefault()
    }
    root.addEventListener("wheel", wheel, { passive: false })
    const observer = new ResizeObserver(request)
    slides.forEach((slide) => observer.observe(slide))
    window.addEventListener("scroll", request, { passive: true })
    reduce.addEventListener("change", mode)
    return () => {
      disposed = true
      navigate.current = null
      stopTravel()
      window.removeEventListener("pointerdown", stopTravel)
      window.removeEventListener("keydown", stopTravel)
      window.removeEventListener("resize", stopTravel)
      cancelAnimationFrame(frame)
      stopSwing?.()
      observer.disconnect()
      root.removeEventListener("wheel", wheel)
      window.removeEventListener("scroll", request)
      reduce.removeEventListener("change", mode)
    }
  }, [])

  return (
    <main
      className={s.site}
      inert={authMode !== null}
      data-layout="list"
      data-stage={index}
      ref={area}
      onPointerMove={(event) => {
        if (event.pointerType !== "mouse" || !(event.target instanceof Element)) return
        const pane = event.target.closest<HTMLElement>("." + s.glass)
        if (!pane || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return
        const rect = pane.getBoundingClientRect()
        pane.style.setProperty(
          "--shine",
          event.clientX - rect.left + "px " + (event.clientY - rect.top) + "px",
        )
      }}
    >
      <div className={s.backdrop} aria-hidden="true">
        <Image
          src={`/landing/${animated ? "plan" : frames[index]}.webp`}
          alt=""
          priority
          unoptimized
          fill
          className={s.photo}
        />
        <canvas className={s.photo} width={1672} height={941} ref={layer} hidden={!animated} />
        <div className={s.light} />
        <div className={s.shade} data-tone="0" />
        <div className={s.shade} />
        <div className={s.shade} data-tone="2" />
        <div className={s.shade} data-tone="5" />
      </div>
      <Navigation showQuestions={() => showQuestions()} showProject={() => setHidden(false)} />
      <section aria-label="От плана до готового интерьера">
        {stages.map(({ id, title, line, text }, i) => {
          const Title = i === 0 ? "h1" : "h2"
          return (
            <article className={s.page} key={id} id={id}>
              {i === last ? (
                <Sheets hidden={hidden}>
                  <StartProject />
                </Sheets>
              ) : (
                <>
                  <div className={s.message}>
                    {i > 0 && <span className={s.step}>Шаг 0{i}</span>}
                    <Title>
                      {title}
                      <br />
                      {line}
                    </Title>
                    <p>{text}</p>
                    {i === 0 && <StartProject />}
                    {i === 1 && (
                      <button aria-haspopup="dialog" onClick={() => showQuestions(1)}>
                        Нет плана квартиры?
                      </button>
                    )}
                  </div>
                </>
              )}
            </article>
          )
        })}
        {stages.map(
          ({ id, note }, i) =>
            note && (
              <span
                key={id}
                className={s.note}
                data-frame={id}
                data-active={index === i}
                aria-hidden={index !== i}
              >
                <span>{note}</span>
              </span>
            ),
        )}
        <div className={s.controls}>
          {index === last ? (
            <button
              className={s.hint}
              aria-controls="result"
              aria-expanded={!hidden}
              onClick={() => setHidden(!hidden)}
            >
              <span>{hidden ? "К проекту" : "Интерьер"}</span>
            </button>
          ) : (
            <button
              className={s.hint}
              aria-label="Перейти ниже"
              onClick={() => navigate.current?.(index + 1)}
            >
              <span className={s.longHint}>
                {index === 0
                  ? "Листайте, чтобы собрать интерьер"
                  : index === last - 1
                    ? "Что вы получите"
                    : "Листайте дальше"}
              </span>
              <span className={s.shortHint}>Далее</span>
            </button>
          )}
          <div className={s.counter} aria-label={`Этап ${index + 1} из ${stages.length}`}>
            0{index + 1}
            <span className={s.track} />
            <span>0{stages.length}</span>
          </div>
          <button
            className={s.circle}
            aria-label="Предыдущий этап"
            onClick={() => navigate.current?.(index ? index - 1 : last)}
          >
            <ArrowUp size={21} />
          </button>
          <button
            className={s.circle}
            aria-label="Следующий этап"
            onClick={() => navigate.current?.(index === last ? 0 : index + 1)}
          >
            <ArrowDown size={21} />
          </button>
        </div>
      </section>
      <Questions dialogRef={questions} firstOpen={firstOpen} />
    </main>
  )
}
