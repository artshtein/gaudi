import * as React from "react"

import { cn } from "@/lib/utils"

/** Нативный select: надёжно работает на телефоне и в e2e. Перекрасить можно здесь. */
function NativeSelect({ className, ...props }: React.ComponentProps<"select">) {
  return (
    <select
      data-slot="native-select"
      className={cn(
        "h-8 w-full rounded-lg border border-input bg-transparent px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50",
        className,
      )}
      {...props}
    />
  )
}

export { NativeSelect }
