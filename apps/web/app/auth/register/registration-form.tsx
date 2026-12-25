"use client"

import { useRouter } from "next/navigation"
import { useState } from "react"

import { Checkbox } from "@/components/ui/checkbox"
import { useConsent, useRegister } from "@/features/auth/model/hooks"
import { afterRegisterHref } from "@/features/welcome/model/once"
import { errorMessage } from "@/lib/http"

import { AuthField } from "../auth-field"
import s from "../auth.module.css"

export function RegistrationForm() {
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
      { onSuccess: (user) => router.push(afterRegisterHref(user.id)) },
    )
  }

  const error = localError ?? (register.error ? errorMessage(register.error) : null)

  return (
    <form
      onSubmit={onSubmit}
      onChange={() => {
        if (localError) setLocalError(null)
        if (register.isError) register.reset()
      }}
      className={s.form}
      noValidate
      aria-labelledby="registration-title"
    >
      <h1 id="registration-title">Регистрация</h1>
      <p className={s.lead}>Займёт минуту. Затем вы сможете добавить план квартиры.</p>
      <AuthField
        name="name"
        autoComplete="given-name"
        value={form.name}
        onChange={(name) => setForm({ ...form, name })}
      />
      <AuthField
        name="email"
        autoComplete="email"
        value={form.email}
        onChange={(email) => setForm({ ...form, email })}
      />
      <AuthField
        name="password"
        autoComplete="new-password"
        value={form.password}
        onChange={(password) => setForm({ ...form, password })}
        aria-describedby="hint"
      />
      <p className={s.hint} id="hint">
        Минимум 8 символов, буква и цифра
      </p>
      <div className={s.agreement}>
        <Checkbox
          id="consent"
          checked={agreed}
          onCheckedChange={(v) => {
            setAgreed(Boolean(v))
            setLocalError(null)
          }}
          className={s.checkbox}
        />
        <div>
          <label htmlFor="consent">Согласен на обработку персональных данных</label>
          <button
            type="button"
            className={s.textButton}
            aria-expanded={showConsent}
            aria-controls="terms"
            onClick={() => setShowConsent(!showConsent)}
          >
            {showConsent ? "Скрыть текст" : "Текст согласия"}
          </button>
        </div>
      </div>
      {consent.isPending && (
        <p role="status" className={s.notice}>
          Загружаем текст согласия…
        </p>
      )}
      {consent.isError && (
        <p role="alert" className={s.notice}>
          Не удалось загрузить текст согласия.{" "}
          <button className={s.textButton} type="button" onClick={() => consent.refetch()}>
            Повторить
          </button>
        </p>
      )}
      <div id="terms" hidden={!showConsent || !consent.data} className={s.terms} tabIndex={0}>
        {consent.data?.text}
      </div>
      {error && (
        <p role="alert" className={s.notice}>
          {error}
        </p>
      )}
      <button type="submit" className={s.submit} disabled={register.isPending || !consent.data}>
        {register.isPending ? "Создаём аккаунт…" : "Зарегистрироваться"}
      </button>
    </form>
  )
}
