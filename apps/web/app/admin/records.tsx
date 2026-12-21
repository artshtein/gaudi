import {
  CircleAlert,
  CircleCheck,
  CircleEllipsis,
  CircleX,
  Clock3,
  Eye,
  EyeOff,
  FilePenLine,
  Headset,
  type LucideIcon,
  ScanLine,
  Search,
  ShieldCheck,
  UserRound,
} from "lucide-react"
import type { ComponentProps, ReactNode } from "react"

import { Input } from "@/components/ui/input"

import s from "./admin.module.css"

export function SearchField(props: ComponentProps<typeof Input>) {
  return (
    <div className={s.search}>
      <Search aria-hidden size={17} />
      <Input type="search" {...props} />
    </div>
  )
}

export function Records({
  kind,
  columns,
  children,
}: {
  kind: "orders" | "plans" | "measurers" | "projects" | "users" | "templates"
  columns: string[]
  children: ReactNode
}) {
  return (
    <div className={s.records} data-list={kind}>
      <div className={s.columns} aria-hidden>
        {columns.map((label) => (
          <span key={label}>{label}</span>
        ))}
      </div>
      <ul>{children}</ul>
    </div>
  )
}

export function ItemTitle({
  children,
  description,
}: {
  children: ReactNode
  description?: ReactNode
}) {
  return (
    <div className={s.item}>
      <div>{children}</div>
      {description && <p>{description}</p>}
    </div>
  )
}

type StatusStyle = [icon: LucideIcon, tone?: "ready" | "pending" | "alert"]
const statusStyles: Record<string, StatusStyle> = {
  queued: [Clock3, "pending"],
  generating: [CircleEllipsis],
  review: [Clock3, "pending"],
  approved: [CircleCheck, "ready"],
  delivered: [CircleCheck, "ready"],
  failed: [CircleAlert, "alert"],
  cancelled: [CircleX, "alert"],
  needs_operator: [Clock3, "pending"],
  done: [CircleCheck, "ready"],
  published: [Eye, "ready"],
  hidden: [EyeOff],
  draft: [FilePenLine],
  plan_pending: [Clock3, "pending"],
  plan_recognizing: [ScanLine],
  plan_review: [Clock3, "pending"],
  plan_confirmed: [CircleCheck, "ready"],
  brief_in_progress: [FilePenLine],
  brief_done: [CircleCheck, "ready"],
  tz_review: [Clock3, "pending"],
  tz_confirmed: [CircleCheck, "ready"],
  concept_selection: [CircleEllipsis],
  concept_selected: [CircleCheck, "ready"],
  order_queued: [CircleCheck, "ready"],
  client: [UserRound],
  operator: [Headset],
  admin: [ShieldCheck],
}

export function Status({ value, children }: { value: string; children: ReactNode }) {
  const [Icon, tone] = statusStyles[value] ?? [CircleEllipsis]
  return (
    <span data-status={value} data-tone={tone} className={s.status}>
      <Icon aria-hidden size={17} strokeWidth={1.6} />
      {children}
    </span>
  )
}
