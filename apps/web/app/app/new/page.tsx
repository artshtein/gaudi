"use client"

import { useRouter } from "next/navigation"
import { useState } from "react"

import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { useCreateProject } from "@/features/projects/model/hooks"
import { CITY_LABELS, projectHref } from "@/features/projects/model/routes"
import { cn } from "@/lib/utils"
import { errorMessage, type City } from "@/lib/http"

const CITIES = Object.entries(CITY_LABELS) as [City, string][]

export default function NewProjectPage() {
  const router = useRouter()
  const create = useCreateProject()
  const [title, setTitle] = useState("Моя квартира")
  const [city, setCity] = useState<City | null>(null)
  const [address, setAddress] = useState("")
  const [touched, setTouched] = useState(false)

  function onSubmit(e: React.FormEvent) {
    e.preventDefault()
    setTouched(true)
    if (!city) return
    create.mutate(
      { title: title.trim() || "Моя квартира", city, address: address.trim() || null },
      { onSuccess: (p) => router.push(projectHref(p)) },
    )
  }

  return (
    <Card className="mx-auto max-w-lg">
      <CardHeader>
        <CardTitle>Новый проект</CardTitle>
      </CardHeader>
      <CardContent>
        <form onSubmit={onSubmit} className="space-y-5">
          <div className="space-y-2">
            <Label htmlFor="title">Название</Label>
            <Input
              id="title"
              value={title}
              maxLength={120}
              onChange={(e) => setTitle(e.target.value)}
            />
          </div>
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">Город</legend>
            <div className="grid gap-2 sm:grid-cols-3" role="radiogroup">
              {CITIES.map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  role="radio"
                  aria-checked={city === value}
                  onClick={() => setCity(value)}
                  className={cn(
                    "rounded-lg border px-3 py-2 text-sm transition-colors",
                    city === value ? "border-primary bg-primary/5 font-medium" : "hover:bg-muted",
                  )}
                >
                  {label}
                </button>
              ))}
            </div>
            {touched && !city && <p className="text-sm text-destructive">Выберите город</p>}
          </fieldset>
          <div className="space-y-2">
            <Label htmlFor="address">Адрес или ЖК (по желанию)</Label>
            <Input
              id="address"
              value={address}
              maxLength={300}
              placeholder="Например, ЖК «Северный», корпус 2"
              onChange={(e) => setAddress(e.target.value)}
            />
          </div>
          {create.error && (
            <Alert variant="destructive">
              <AlertDescription>{errorMessage(create.error)}</AlertDescription>
            </Alert>
          )}
          <Button type="submit" className="w-full" disabled={create.isPending}>
            {create.isPending ? "Создаём…" : "Создать и перейти к плану"}
          </Button>
        </form>
      </CardContent>
    </Card>
  )
}
