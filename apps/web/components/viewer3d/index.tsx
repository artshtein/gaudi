"use client"

import dynamic from "next/dynamic"
import { useEffect, useState } from "react"

import { ErrorState, LoadingState } from "@/components/screen-states"

import type { Scene } from "./convert"
import { hasWebGL } from "./webgl"

export type { Scene } from "./convert"
export { useDesignScene, useProjectScene } from "./hooks"

/** three грузится отдельным чанком только на странице 3D. */
const Lazy = dynamic(() => import("./viewer3d").then((m) => m.Viewer3D), {
  ssr: false,
  loading: () => <LoadingState rows={1} />,
})

export function Viewer3D({ scene }: { scene: Scene }) {
  const [webgl, setWebgl] = useState<boolean | null>(null)
  useEffect(() => setWebgl(hasWebGL()), [])
  if (webgl === null) return <LoadingState rows={1} />
  if (!webgl)
    return (
      <ErrorState message="Браузер не показывает 3D. Включите аппаратное ускорение или откройте страницу в другом браузере" />
    )
  return <Lazy scene={scene} />
}
