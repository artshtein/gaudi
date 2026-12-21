"use client"

import { Eye, EyeOff } from "lucide-react"
import { useState } from "react"

import { Input } from "@/components/ui/input"

import s from "./auth.module.css"

const labels = { name: "Имя", email: "Email", password: "Пароль" }

export function AuthField({
  name,
  value,
  onChange,
  autoComplete,
  ...props
}: {
  name: keyof typeof labels
  value: string
  onChange: (value: string) => void
  autoComplete: string
  "aria-describedby"?: string
}) {
  const [visible, setVisible] = useState(false)
  const type = name === "email" ? "email" : name === "password" && !visible ? "password" : "text"
  return (
    <div className={s.field}>
      <Input
        {...props}
        id={name}
        name={name}
        type={type}
        placeholder=" "
        minLength={autoComplete === "new-password" ? 8 : undefined}
        autoComplete={autoComplete}
        required
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
      <label htmlFor={name}>{labels[name]}</label>
      {name === "password" && (
        <button
          type="button"
          className={s.toggle}
          aria-label={visible ? "Скрыть символы" : "Показать символы"}
          aria-controls="password"
          onClick={() => setVisible(!visible)}
        >
          {visible ? <EyeOff /> : <Eye />}
        </button>
      )}
    </div>
  )
}
