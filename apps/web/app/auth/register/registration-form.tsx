"use client"

import { useRouter } from "next/navigation"
import { useState } from "react"

import { Checkbox } from "@/components/ui/checkbox"
import { useConsent, useRegister } from "@/features/auth/model/hooks"
import { afterRegisterHref } from "@/features/welcome/model/once"
import { errorMessage } from "@/lib/http"

import { AuthField } from "../auth-field"
import s from "../auth.module.css"

type Problem = { field: "name" | "email" | "password" | "consent"; text: string }

/** Первое незаполненное поле сверху вниз: на нём и ставим курсор. */
function check(
  form: { name: string; email: string; password: string },
  agreed: boolean,
): Problem | null {
  if (!form.name.trim()) return { field: "name", text: "Введите имя" }
  if (!form.email.trim()) return { field: "email", text: "Введите email" }
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email.trim()))
    return { field: "email", text: "Проверьте email, например anna@example.com" }
  if (!/[a-zа-яё]/i.test(form.password) || !/\d/.test(form.password) || form.password.length < 8)
    return {
      field: "password",
      text: "Пароль: минимум 8 символов, хотя бы одна буква и одна цифра",
    }
  if (!agreed)
    return { field: "consent", text: "Чтобы продолжить, дайте согласие на обработку данных" }
  return null
}

export function RegistrationForm() {
  const router = useRouter()
  const consent = useConsent()
  const register = useRegister()
  const [form, setForm] = useState({ name: "", email: "", password: "" })
  const [agreed, setAgreed] = useState(false)
  const [showConsent, setShowConsent] = useState(false)
  const [localError, setLocalError] = useState<Problem | null>(null)

  function onSubmit(e: React.FormEvent) {
    e.preventDefault()
    const problem = check(form, agreed)
    setLocalError(problem)
    if (problem) return document.getElementById(problem.field)?.focus()
    if (!consent.data) return
    register.mutate(
      { ...form, consent_version: consent.data.version },
      { onSuccess: (user) => router.push(afterRegisterHref(user.id)) },
    )
  }

  const serverError = register.error ? errorMessage(register.error) : null
  // ошибка стоит под своим полем: искать её у кнопки не нужно
  const problem = (field: Problem["field"]) =>
    localError?.field === field && (
      <p role="alert" id={`${field}-error`} className={`${s.notice} ${s.fieldError}`}>
        {localError.text}
      </p>
    )
  const describe = (field: Problem["field"], hint?: string) =>
    localError?.field === field ? `${field}-error` : hint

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
        aria-invalid={localError?.field === "name"}
        autoComplete="given-name"
        value={form.name}
        onChange={(name) => setForm({ ...form, name })}
        aria-describedby={describe("name")}
      />
      {problem("name")}
      <AuthField
        name="email"
        aria-invalid={localError?.field === "email"}
        autoComplete="email"
        value={form.email}
        onChange={(email) => setForm({ ...form, email })}
        aria-describedby={describe("email")}
      />
      {problem("email")}
      <AuthField
        name="password"
        aria-invalid={localError?.field === "password"}
        autoComplete="new-password"
        value={form.password}
        onChange={(password) => setForm({ ...form, password })}
        aria-describedby={describe("password", "hint")}
      />
      {problem("password") || (
        <p className={s.hint} id="hint">
          Минимум 8 символов, буква и цифра
        </p>
      )}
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
      {problem("consent")}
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
      {serverError && (
        <p role="alert" className={s.notice}>
          {serverError}
        </p>
      )}
      <button type="submit" className={s.submit} disabled={register.isPending || !consent.data}>
        {register.isPending ? "Создаём аккаунт…" : "Зарегистрироваться"}
      </button>
    </form>
  )
}
