"use client"

import Link from "next/link"
import { use, useEffect, useState } from "react"
import { toast } from "sonner"

import { EmptyState, ErrorState, LoadingState } from "@/components/screen-states"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Label } from "@/components/ui/label"
import {
  ORDER_STATUS,
  fmtDate,
  useApproveDesign,
  useOrderDesign,
  usePatchDesign,
  useRegenerate,
} from "@/features/admin/model/hooks"
import { errorMessage, type Schemas } from "@/lib/http"

import s from "../../admin.module.css"
import { Status } from "../../records"
import { Layouts } from "./layouts"

type Design = Schemas["DesignVersionOut"]
type View = Schemas["OrderDesignOut"]

const BUSY = ["queued", "generating"]
const CLOSED = ["delivered", "cancelled"]

export default function OrderReview({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const q = useOrderDesign(id)

  if (q.isPending) return <LoadingState rows={4} />
  if (q.isError) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
  const v = q.data

  return (
    <section className={s.review}>
      <div className="space-y-1">
        <Link href="/admin/orders" className="text-sm underline underline-offset-2">
          ← Заказы
        </Link>
        <h1 className="text-xl font-medium">Проверка проекта</h1>
        <p className="text-sm text-muted-foreground" aria-live="polite">
          <Status value={v.order_status}>{ORDER_STATUS[v.order_status]}</Status>
          {v.delivered_at && <> · отправлен клиенту {fmtDate(v.delivered_at)}</>}
        </p>
      </div>
      <JobState view={v} />
      {v.design ? (
        <DesignReview orderId={id} view={v} design={v.design} />
      ) : (
        !BUSY.includes(v.order_status) && (
          <EmptyState title="Версий пока нет" text="Запустите генерацию, чтобы получить проект." />
        )
      )}
      {!CLOSED.includes(v.order_status) && <Regenerate orderId={id} view={v} />}
    </section>
  )
}

function JobState({ view }: { view: View }) {
  if (BUSY.includes(view.order_status))
    return (
      <Alert>
        <AlertTitle>Генерация идёт</AlertTitle>
        <AlertDescription>Обычно 5-10 минут. Страница обновится сама.</AlertDescription>
      </Alert>
    )
  if (view.order_status === "failed")
    return (
      <Alert variant="destructive">
        <AlertTitle>Генерация не удалась</AlertTitle>
        <AlertDescription>
          <p>{view.job?.error ?? "Причина неизвестна"}</p>
          {view.design && <p>Прошлую версию можно отправить клиенту.</p>}
        </AlertDescription>
      </Alert>
    )
  return null
}

function Regenerate({ orderId, view }: { orderId: string; view: View }) {
  const regen = useRegenerate(orderId)
  // закреплённые дизайнером расстановки новая генерация не сбрасывает
  const picked = (view.design?.layouts ?? []).filter((r) => r.picked)
  const kept = { layout_picks: Object.fromEntries(picked.map((r) => [r.room_id, r.chosen])) }
  return (
    <Button
      variant="outline"
      disabled={regen.isPending || BUSY.includes(view.order_status)}
      onClick={() =>
        regen.mutate(kept, {
          onSuccess: () => toast.success("Генерация запущена"),
          onError: (e) => toast.error(errorMessage(e)),
        })
      }
    >
      Перегенерировать
    </Button>
  )
}

function DesignReview({ orderId, view, design }: { orderId: string; view: View; design: Design }) {
  const patch = usePatchDesign(view.order_id, design.version)
  const approve = useApproveDesign(view.order_id, design.version)
  const [note, setNote] = useState(design.note)
  const [confirm, setConfirm] = useState(false)
  // новая версия: заметка своя; несохранённый текст старой версии не переносим молча
  useEffect(() => setNote(design.note), [design.version]) // eslint-disable-line react-hooks/exhaustive-deps

  const locked = design.status === "approved" || CLOSED.includes(view.order_status)
  const open = design.hard.filter((h) => !h.acknowledged)
  const latest = design.version === view.versions
  const canApprove = !locked && latest && !BUSY.includes(view.order_status) && open.length === 0

  const ack = (key: string, on: boolean) => {
    const keys = design.hard.filter((h) => h.acknowledged).map((h) => h.key)
    patch.mutate(
      { acknowledged: on ? [...keys, key] : keys.filter((k) => k !== key) },
      { onError: (e) => toast.error(errorMessage(e)) },
    )
  }

  return (
    <div className={s.version}>
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="font-medium">
          Версия {design.version} из {view.versions} · {fmtDate(design.created_at)}
        </h2>
        {design.pdf_url && (
          <a href={design.pdf_url} target="_blank" rel="noreferrer" className={s.action}>
            Открыть PDF
          </a>
        )}
        <Link href={`/admin/orders/${orderId}/3d?version=${design.version}`} className={s.action}>
          3D-вид
        </Link>
      </div>

      {design.previews.length > 0 ? (
        <ul className={s.sheets} aria-label="Листы проекта">
          {design.previews.map((src, i) => (
            <li key={src}>
              <a href={src} target="_blank" rel="noreferrer">
                {/* eslint-disable-next-line @next/next/no-img-element -- presigned URL, next/image не нужен */}
                <img
                  src={src}
                  alt={design.preview_titles[i] ?? `Страница ${i + 1}`}
                  loading="lazy"
                  className="aspect-[1.41] w-full rounded border object-contain"
                />
              </a>
              <p className="mt-1 text-xs text-muted-foreground">
                {design.preview_titles[i] ?? `Страница ${i + 1}`}
              </p>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">Превью листов нет, откройте PDF.</p>
      )}

      <Layouts
        key={design.version}
        orderId={orderId}
        rooms={design.layouts}
        disabled={locked || !latest || BUSY.includes(view.order_status)}
      />

      <div className={s.block}>
        <h3 className="font-medium">Жёсткие нарушения</h3>
        {design.hard.length === 0 ? (
          <p className="text-sm text-muted-foreground">Нет.</p>
        ) : (
          <ul className="space-y-2" aria-label="Жёсткие нарушения">
            {design.hard.map((h) => (
              <li key={h.key} className="flex items-start gap-3 rounded-lg border p-3 text-sm">
                <Checkbox
                  id={`ack-${h.key}`}
                  aria-describedby={`hard-${h.key}`}
                  checked={h.acknowledged}
                  disabled={locked || patch.isPending}
                  onCheckedChange={(on) => ack(h.key, Boolean(on))}
                />
                <div className="space-y-1">
                  <Label htmlFor={`ack-${h.key}`} className="font-normal">
                    Решит дизайнер
                  </Label>
                  <p id={`hard-${h.key}`}>
                    <b>{h.code}</b>: {h.text}
                  </p>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>

      <List title="Замечания" items={design.soft} />
      <List title="Задачи дизайнеру" items={design.designer_todo} />

      <div className={s.block}>
        <Label htmlFor="note">Заметка к версии</Label>
        <textarea
          id="note"
          value={note}
          maxLength={2000}
          disabled={locked}
          onChange={(e) => setNote(e.target.value)}
          className="min-h-24 w-full rounded-lg border bg-transparent p-2 text-sm disabled:opacity-50"
        />
        <Button
          variant="outline"
          size="sm"
          disabled={locked || patch.isPending || note === design.note}
          onClick={() =>
            patch.mutate(
              { note },
              {
                onSuccess: () => toast.success("Заметка сохранена"),
                onError: (e) => toast.error(errorMessage(e)),
              },
            )
          }
        >
          Сохранить заметку
        </Button>
      </div>

      {!locked && (
        <div className="space-y-2">
          {open.length > 0 && (
            <p className="text-sm text-muted-foreground">
              Отметьте жёсткие нарушения, которые решит дизайнер, или перегенерируйте проект.
            </p>
          )}
          {confirm ? (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm">Клиент сразу получит PDF, изменить будет нельзя.</span>
              <Button
                disabled={approve.isPending}
                onClick={() =>
                  approve.mutate(undefined, {
                    onSuccess: () => toast.success("Проект отправлен клиенту"),
                    onError: (e) => toast.error(errorMessage(e)),
                    onSettled: () => setConfirm(false),
                  })
                }
              >
                Да, отправить
              </Button>
              <Button variant="ghost" onClick={() => setConfirm(false)}>
                Не отправлять
              </Button>
            </div>
          ) : (
            <Button disabled={!canApprove} onClick={() => setConfirm(true)}>
              Одобрить и отправить
            </Button>
          )}
        </div>
      )}
    </div>
  )
}

function List({ title, items }: { title: string; items: string[] }) {
  return (
    <div className={s.block}>
      <h3 className="font-medium">{title}</h3>
      {items.length === 0 ? (
        <p className="text-sm text-muted-foreground">Нет.</p>
      ) : (
        <ul className="list-disc space-y-1 pl-5 text-sm">
          {items.map((t, i) => (
            <li key={i}>{t}</li>
          ))}
        </ul>
      )}
    </div>
  )
}
