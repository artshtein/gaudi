"use client"

import { ArrowRight } from "lucide-react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { use, useEffect, useState } from "react"

import { useManualPlan, useOpenDraft, usePlan } from "@/features/plan/model/hooks"
import { errorMessage } from "@/lib/http"

import frame from "../choice.module.css"
import { PlanLink, PlanNext } from "../plan-link"
import { PlanDrawing } from "./plan-drawing"
import s from "./scan.module.css"
import { Stages } from "./stages"

function Underlay({ url, waiting }: { url: string; waiting: boolean }) {
  // Подписанный адрес обновляется при опросе, сам лист остаётся прежним.
  const [src, setSrc] = useState(url)
  const [failed, setFailed] = useState(false)
  if (failed && src === url) return <p role="status">Не удалось показать файл.</p>
  return (
    <div className={s.sheet} data-waiting={waiting}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={failed ? url : src}
        alt="Загруженный план"
        onError={() => {
          setSrc(url)
          setFailed(true)
        }}
        onLoad={(e) => {
          setSrc(e.currentTarget.src)
          setFailed(false)
        }}
      />
    </div>
  )
}

// Инженеру замечание написано иначе: клиенту важно, что сделать самому.
const RETAKE_TEXT: Record<string, string> = {
  not_a_plan: "На картинке не нашли стен. Проверьте, что это план квартиры целиком.",
}

export default function ProcessingPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const plan = usePlan(id, true)
  const manual = useManualPlan(id)
  const draft = useOpenDraft(id)
  const d = plan.data
  const destination = d?.has_apartment
    ? "review"
    : d && d.pages.length > 1 && d.chosen_page === null
      ? "upload"
      : null
  useEffect(() => {
    if (destination) router.replace(`/app/p/${id}/plan/${destination}`)
  }, [destination, id, router])

  const retake = d?.retake?.length ? d.retake : null
  const waiting = d?.job_status === "queued" || d?.job_status === "running"
  const manualAllowed = d?.job_status === "needs_operator" || d?.job_status === "failed"
  const draftReady = manualAllowed && Boolean(d?.draft_ready)
  const title = waiting
    ? "Распознаём план"
    : draftReady
      ? "Черновик плана готов"
      : d?.job_status === "failed"
        ? "Не удалось распознать план"
        : d?.job_status
          ? "План у нас"
          : "Загрузите план квартиры"
  const upload = `/app/p/${id}/plan/upload`

  return (
    <section className={frame.choice}>
      <div className={frame.copy} aria-live="polite">
        {plan.isError && !d ? (
          <>
            <h2>План недоступен</h2>
            <p role="alert">{errorMessage(plan.error)}</p>
            <button type="button" className={frame.link} onClick={() => plan.refetch()}>
              Попробовать снова
            </button>
          </>
        ) : !d || destination ? (
          <h2>Открываем план…</h2>
        ) : (
          <>
            <h2>{title}</h2>
            {waiting ? (
              <>
                <p>Обычно это занимает меньше минуты. Страницу можно не обновлять.</p>
                <Stages stage={d.job_stage ?? null} />
              </>
            ) : (
              d.job_message && (
                <p>
                  {draftReady
                    ? "План сложный, в черновике могут быть ошибки. Исправьте их сами или дождитесь инженера, обычно это до 2 часов в рабочее время."
                    : d.job_message}
                </p>
              )
            )}
            {!waiting && retake && (
              <div className={s.retake}>
                <h3>Быстрее будет прислать другой файл</h3>
                {retake.map((i) => (
                  <p key={i.code}>{RETAKE_TEXT[i.code] ?? i.text}</p>
                ))}
              </div>
            )}
            {!waiting && d.job_status !== "done" && (
              <PlanLink className={frame.link} href={upload}>
                {d.job_status ? "Загрузить другой файл" : "Выбрать файл"}
              </PlanLink>
            )}
            {manualAllowed && (
              <div className={s.actions}>
                <PlanNext>
                  {draftReady ? (
                    <button
                      type="button"
                      disabled={draft.isPending}
                      onClick={() =>
                        draft.mutate(undefined, {
                          onSuccess: () => router.push(`/app/p/${id}/plan/review`),
                        })
                      }
                    >
                      Открыть черновик
                      <ArrowRight size={19} aria-hidden />
                    </button>
                  ) : (
                    <button type="button" onClick={() => router.push(`/app/p/${id}/brief`)}>
                      Пока заполнить анкету
                      <ArrowRight size={19} aria-hidden />
                    </button>
                  )}
                </PlanNext>
                {draft.error && <p role="alert">{errorMessage(draft.error)}</p>}
                {draftReady && (
                  <Link className={frame.link} href={`/app/p/${id}/brief`}>
                    Пока заполнить анкету
                  </Link>
                )}
                <button
                  className={frame.link}
                  type="button"
                  disabled={manual.isPending}
                  onClick={() =>
                    manual.mutate(Boolean(d.underlay_url), {
                      onSuccess: () => router.push(`/app/p/${id}/plan/review`),
                    })
                  }
                >
                  {d.underlay_url
                    ? "Нарисовать план поверх загруженного"
                    : "Нарисовать план самому"}
                </button>
                {manual.error && <p role="alert">{errorMessage(manual.error)}</p>}
              </div>
            )}
          </>
        )}
      </div>
      <figure className={frame.panel}>
        {d?.underlay_url ? (
          <Underlay
            key={`${d.source_id}-${d.chosen_page}`}
            url={d.underlay_url}
            waiting={waiting}
          />
        ) : (
          <div className={s.example}>
            <PlanDrawing waiting={waiting} />
            <figcaption>Пример планировки</figcaption>
          </div>
        )}
      </figure>
    </section>
  )
}
