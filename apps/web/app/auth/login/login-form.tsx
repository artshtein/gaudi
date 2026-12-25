"use client"

import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { useState } from "react"

import { afterLoginHref, useLogin } from "@/features/auth/model/hooks"
import { errorMessage } from "@/lib/http"

import { AuthField } from "../auth-field"
import s from "../auth.module.css"

export function LoginForm() {
  const router = useRouter()
  const next = useSearchParams().get("next")
  const login = useLogin()
  const [form, setForm] = useState({ email: "", password: "" })

  function onSubmit(e: React.FormEvent) {
    e.preventDefault()
    login.mutate(form, {
      onSuccess: ({ projects }) => {
        const href = afterLoginHref(projects, next)
        router.push(!projects.length && href === "/app" ? "/app/new" : href)
      },
    })
  }

  return (
    <form
      className={s.form}
      onSubmit={onSubmit}
      aria-labelledby="login-title"
      onChange={() => {
        if (login.isError) login.reset()
      }}
    >
      <h1 id="login-title">Вход</h1>
      <p className={s.lead}>Войдите, чтобы продолжить работу над проектом.</p>
      <AuthField
        name="email"
        autoComplete="email"
        value={form.email}
        onChange={(email) => setForm({ ...form, email })}
      />
      <AuthField
        name="password"
        autoComplete="current-password"
        value={form.password}
        onChange={(password) => setForm({ ...form, password })}
      />
      <div className={s.loginActions}>
        {login.error && (
          <p role="alert" className={s.notice}>
            {errorMessage(login.error)}
          </p>
        )}
        <button type="submit" className={s.submit} disabled={login.isPending}>
          {login.isPending ? "Входим…" : "Войти"}
        </button>
        <p className={s.login}>
          <span>Нет аккаунта?</span> <Link href="/auth/register">Зарегистрироваться</Link>
        </p>
      </div>
    </form>
  )
}
