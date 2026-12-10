import type { Project } from "@/lib/http"

export function projectHref(p: Pick<Project, "id" | "step">): string {
  return `/app/p/${p.id}/${p.step.route}`
}

export const CITY_LABELS = {
  moscow: "Москва",
  spb: "Санкт-Петербург",
  other: "Другой город",
} as const
