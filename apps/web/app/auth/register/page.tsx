"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { useState } from "react"

import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Checkbox } from "@/components/ui/checkbox"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { useConsent, useRegister } from "@/features/auth/model/hooks"
import { errorMessage } from "@/lib/http"

export default function RegisterPage() {
  const router = useRouter()
  const consent = useConsent()
  const register = useRegister()
  const [form, setForm] = useState({ name: "", email: "", password: "" })
  const [agreed, setAgreed] = useState(false)
  const [showConsent, setShowConsent] = useState(false)
  const [localError, setLocalError] = useState<string | null>(null)

  function onSubmit(e: React.FormEvent) {
    e.preventDefault()
    setLocalError(null)
    if (!agreed) return setLocalError("Чтобы продолжить, дайте согласие на обработку данных")
    if (
      !/[a-zа-яё]/i.test(form.password) ||
      !/\d/.test(form.password) ||
      form.password.length < 8
    ) {
      return setLocalError("Пароль: минимум 8 символов, хотя бы одна буква и одна цифра")
    }
    if (!consent.data) return
    register.mutate(
      { ...form, consent_version: consent.data.version },
      { onSuccess: () => router.push("/app/new") },
    )
  }

  const error = localError ?? (register.error ? errorMessage(register.error) : null)

  return (
    <Card>
      <CardHeader>
        <CardTitle>Регистрация</CardTitle>
        <CardDescription>Займёт минуту. Потом сразу перейдём к плану квартиры.</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={onSubmit} className="space-y-4" noValidate>
          <div className="space-y-2">
            <Label htmlFor="name">Имя</Label>
            <Input
              id="name"
              autoComplete="given-name"
              required
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="email">Email</Label>
            <Input
              id="email"
              type="email"
              autoComplete="email"
              required
              value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="password">Пароль</Label>
            <Input
              id="password"
              type="password"
              autoComplete="new-password"
              required
              minLength={8}
              value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })}
            />
            <p className="text-xs text-muted-foreground">Минимум 8 символов, буква и цифра</p>
          </div>
          <div className="flex items-start gap-3">
            <Checkbox
              id="consent"
              checked={agreed}
              onCheckedChange={(v) => setAgreed(Boolean(v))}
            />
            <div className="text-sm leading-snug">
              <Label htmlFor="consent" className="inline font-normal">
                Согласен на обработку персональных данных
              </Label>{" "}
              <button
                type="button"
                className="underline underline-offset-2"
                onClick={() => setShowConsent((v) => !v)}
              >
                {showConsent ? "Скрыть текст" : "Текст согласия"}
              </button>
            </div>
          </div>
          {showConsent && consent.data && (
            <p className="rounded-md bg-muted p-3 text-xs text-muted-foreground">
              {consent.data.text}
            </p>
          )}
          {error && (
            <Alert variant="destructive">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}
          <Button type="submit" className="w-full" disabled={register.isPending || !consent.data}>
            {register.isPending ? "Создаём аккаунт…" : "Зарегистрироваться"}
          </Button>
          <p className="text-center text-sm text-muted-foreground">
            Уже есть аккаунт?{" "}
            <Link href="/auth/login" className="underline underline-offset-2">
              Войти
            </Link>
          </p>
        </form>
      </CardContent>
    </Card>
  )
}
