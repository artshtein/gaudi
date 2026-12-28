/** Конфиг анкеты: packages/brief/brief.yaml, отдаётся API как есть (GET /api/v1/brief/config). */
export type Rule = unknown

export type Option = {
  id: string
  label: string
  value?: unknown
  image?: string | null
  hex?: string
  exclusive?: boolean
  show_if?: Rule
}

export type QuestionType =
  | "single"
  | "multi"
  | "scale"
  | "people"
  | "rooms"
  | "rank"
  | "palette"
  | "pairs"
  | "text"
  | "photos"

export type Question = {
  id: string
  type: QuestionType
  text: string
  hint?: string
  options?: Option[]
  rows?: { id: string; label: string; show_if?: Rule }[]
  values?: { id: string; label: string }[]
  images?: boolean
  limit?: number
  count?: number
  max_length?: number
  min_label?: string
  max_label?: string
  required?: boolean
  default?: unknown
  default_if?: Rule
  show_if?: Rule
  maps_to: string
}

export type Block = { id: string; title: string; show_if?: Rule; questions: Question[] }

export type BriefConfig = {
  version: number
  styles: { id: string; label: string; image?: string | null }[]
  style_pairs: [string, string][]
  palette: { id: string; label: string; hex: string }[]
  blocks: Block[]
}

export type Person = {
  role: "adult" | "child" | "elderly"
  age?: number | null
  gender?: "m" | "f" | null
}
/** Картинка клиента в ответе на вопрос типа photos; tags это id вариантов вопроса. */
export type Photo = { key: string; tags: string[] }
export type Answers = Record<string, unknown>
export type PlanVars = Record<string, unknown>
