import type { ReactNode } from "react"

import { ProjectProgress } from "./project-progress"
import s from "./step-navigation.module.css"

export function StepNavigation({
  current,
  back,
  next,
  children,
  immersive = false,
  inactive = false,
}: {
  current: number
  back?: ReactNode
  next?: ReactNode
  children?: ReactNode
  immersive?: boolean
  inactive?: boolean
}) {
  return (
    <div className={s.navigation} data-step-nav={immersive ? "immersive" : "fixed"}>
      <div className={s.controls}>
        <div className={s.back}>{back}</div>
        {children}
        <div className={s.next}>{next}</div>
      </div>
      <ProjectProgress current={current} decorative={inactive} className={s.progress} />
    </div>
  )
}
