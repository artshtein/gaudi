"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { use, useState } from "react"

import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Progress } from "@/components/ui/progress"
import { useChoosePage, useUploadPlan } from "@/features/plan/model/hooks"
import { errorMessage, type Schemas } from "@/lib/http"
import { cn } from "@/lib/utils"

const ACCEPT = ".pdf,.jpg,.jpeg,.png,.webp,.heic,application/pdf,image/*"

export default function UploadPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const upload = useUploadPlan(id)
  const choose = useChoosePage(id)
  const [pct, setPct] = useState(0)
  const [drag, setDrag] = useState(false)
  const [plan, setPlan] = useState<Schemas["PlanOut"] | null>(null)

  const start = (file: File | undefined) => {
    if (!file) return
    setPct(0)
    upload.mutate(
      { file, onProgress: setPct },
      {
        onSuccess: (p) => {
          if (p.pages.length > 1) setPlan(p)
          else router.push(`/app/p/${id}/plan/processing`)
        },
      },
    )
  }

  if (plan) {
    return (
      <section className="space-y-4">
        <h2 className="text-xl font-medium">На какой странице план квартиры?</h2>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {plan.pages.map((pg) => (
            <button
              key={pg.index}
              type="button"
              onClick={() => choose.mutate(pg.index, { onSuccess: setPlan })}
              className={cn(
                "overflow-hidden rounded-lg border-2 text-sm",
                plan.chosen_page === pg.index ? "border-primary" : "border-transparent",
              )}
              aria-pressed={plan.chosen_page === pg.index}
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={pg.url} alt={`Страница ${pg.index + 1}`} className="w-full bg-muted" />
              <span className="block p-1">Страница {pg.index + 1}</span>
            </button>
          ))}
        </div>
        <Button
          onClick={() => router.push(`/app/p/${id}/plan/processing`)}
          disabled={choose.isPending}
        >
          Дальше
        </Button>
      </section>
    )
  }

  return (
    <section className="max-w-xl space-y-4">
      <h2 className="text-xl font-medium">Загрузите план квартиры</h2>
      <p className="text-sm text-muted-foreground">
        PDF, JPG, PNG или WEBP до 25 МБ. План есть в договоре долевого участия, на сайте
        застройщика, на Циане или в поэтажном плане БТИ.
      </p>
      <label
        onDragOver={(e) => {
          e.preventDefault()
          setDrag(true)
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDrag(false)
          start(e.dataTransfer.files[0])
        }}
        className={cn(
          "flex cursor-pointer flex-col items-center gap-2 rounded-xl border-2 border-dashed p-10 text-center",
          drag && "border-primary bg-primary/5",
        )}
      >
        <span className="font-medium">Перетащите файл сюда</span>
        <span className="text-sm text-muted-foreground">или нажмите, чтобы выбрать</span>
        <input
          type="file"
          accept={ACCEPT}
          className="sr-only"
          aria-label="Файл плана"
          onChange={(e) => start(e.target.files?.[0])}
          disabled={upload.isPending}
        />
      </label>
      {upload.isPending && (
        <div className="space-y-1">
          <Progress value={pct} />
          <p className="text-sm text-muted-foreground">
            {pct < 100 ? `Загружаем: ${pct}%` : "Готовим план…"}
          </p>
        </div>
      )}
      {upload.error && (
        <Alert variant="destructive">
          <AlertDescription>
            {upload.error.message === "upload"
              ? "Файл не загрузился. Проверьте интернет и попробуйте ещё раз"
              : errorMessage(upload.error)}
          </AlertDescription>
        </Alert>
      )}
      <Link href={`/app/p/${id}/plan`} className="text-sm underline underline-offset-2">
        Другой способ
      </Link>
    </section>
  )
}
