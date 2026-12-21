"use client"

import { Select as BaseSelect } from "@base-ui/react/select"
import { Check, ChevronDown } from "lucide-react"

import { cn } from "@/lib/utils"

import s from "./select.module.css"

type SelectProps = {
  id?: string
  "aria-label"?: string
  className?: string
  disabled?: boolean
  value: string
  items: { value: string; label: string }[]
  onValueChange: (value: string) => void
}

export function Select({
  id,
  items,
  value,
  disabled,
  onValueChange,
  className,
  "aria-label": label,
}: SelectProps) {
  return (
    <BaseSelect.Root
      id={id}
      items={items}
      value={value}
      disabled={disabled}
      modal={false}
      onValueChange={(next) => {
        if (next !== null) onValueChange(next)
      }}
    >
      <BaseSelect.Trigger
        data-slot="select-trigger"
        aria-label={label}
        className={cn(
          "flex min-h-9 w-full min-w-0 cursor-pointer items-center justify-between gap-2 rounded-lg border border-input px-2 text-left text-sm disabled:cursor-default disabled:opacity-60",
          s.trigger,
          className,
        )}
      >
        <BaseSelect.Value className="min-w-0 text-pretty" />
        <BaseSelect.Icon className={s.icon}>
          <ChevronDown size={16} strokeWidth={1.6} />
        </BaseSelect.Icon>
      </BaseSelect.Trigger>
      <BaseSelect.Portal>
        <BaseSelect.Positioner
          alignItemWithTrigger={false}
          align="start"
          sideOffset={7}
          collisionPadding={12}
          className={s.positioner}
        >
          <BaseSelect.Popup className={s.popup}>
            <BaseSelect.List className={s.list}>
              {items.map((item) => (
                <BaseSelect.Item key={item.value} value={item.value} className={s.option}>
                  <BaseSelect.ItemText>{item.label}</BaseSelect.ItemText>
                  <BaseSelect.ItemIndicator>
                    <Check size={16} strokeWidth={1.8} />
                  </BaseSelect.ItemIndicator>
                </BaseSelect.Item>
              ))}
            </BaseSelect.List>
          </BaseSelect.Popup>
        </BaseSelect.Positioner>
      </BaseSelect.Portal>
    </BaseSelect.Root>
  )
}
