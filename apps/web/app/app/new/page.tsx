"use client"

import { ArrowLeft, ArrowRight } from "lucide-react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { useState } from "react"

import { StepNavigation } from "@/components/step-navigation"
import { useCreateProject, useProjects } from "@/features/projects/model/hooks"
import { CITY_LABELS, projectHref } from "@/features/projects/model/routes"
import { errorMessage, type City } from "@/lib/http"

import { Skyline } from "./city"
import s from "./project.module.css"

const CITIES = Object.entries(CITY_LABELS) as [City, string][]

export default function NewProjectPage() {
  const router = useRouter()
  const create = useCreateProject()
  const { data: projects } = useProjects()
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
    <>
      <form id="new-project" className={s.form} onSubmit={onSubmit}>
        <h1>Новый проект</h1>
        <p className={s.intro}>
          Сначала укажите город. На следующем шаге вы сможете добавить план квартиры.
        </p>
        <div className={s.field}>
          <label htmlFor="title">Название проекта</label>
          <input
            id="title"
            value={title}
            maxLength={120}
            placeholder="Моя квартира"
            onChange={(e) => setTitle(e.target.value)}
          />
        </div>
        <fieldset>
          <legend id="city-label">Город</legend>
          <div
            className={s.cities}
            role="radiogroup"
            aria-labelledby="city-label"
            aria-required="true"
            aria-invalid={touched && !city}
            aria-describedby={touched && !city ? "city-error" : undefined}
          >
            {CITIES.map(([value, label]) => (
              <label key={value}>
                <input
                  type="radio"
                  name="city"
                  value={value}
                  checked={city === value}
                  onChange={() => setCity(value)}
                />
                <Skyline city={value} />
                <span>{label}</span>
              </label>
            ))}
          </div>
          {touched && !city && (
            <p id="city-error" role="alert" className={s.error}>
              Выберите город
            </p>
          )}
        </fieldset>
        <div className={s.field}>
          <label htmlFor="address">
            Адрес или ЖК <span>по желанию</span>
          </label>
          <input
            id="address"
            value={address}
            maxLength={300}
            placeholder="Например, ЖК «Северный», корпус 2"
            onChange={(e) => setAddress(e.target.value)}
          />
        </div>
        {create.error && (
          <p role="alert" className={s.error}>
            {errorMessage(create.error)}
          </p>
        )}
      </form>
      <StepNavigation
        current={1}
        back={
          <Link href={projects?.length ? "/app" : "/"}>
            <ArrowLeft size={17} aria-hidden />
            Назад
          </Link>
        }
        next={
          <button type="submit" form="new-project" disabled={create.isPending}>
            {create.isPending ? "Создаём…" : "Создать и перейти к плану"}
            <ArrowRight size={19} aria-hidden />
          </button>
        }
      />
    </>
  )
}
