"use client"

import { useMemo } from "react"

import type { Schemas } from "@/lib/http"

import { boxTransform, floorShape, type Box, type Scene } from "./convert"
import { PARTITION, WALL, floorColor, furnitureColor } from "./palette"

function BoxMesh({ b }: { b: Box }) {
  const t = boxTransform(b)
  const color =
    b.kind === "wall" ? WALL : b.kind === "partition" ? PARTITION : furnitureColor(b.ref)
  return (
    <mesh position={t.position} rotation={[0, t.rotationY, 0]}>
      <boxGeometry args={t.size} />
      <meshStandardMaterial color={color} roughness={0.9} />
    </mesh>
  )
}

function Floor({ f }: { f: Schemas["FloorPoly"] }) {
  const shape = useMemo(() => floorShape(f.points), [f.points])
  return (
    <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.001, 0]}>
      <shapeGeometry args={[shape]} />
      <meshStandardMaterial color={floorColor(f.type)} roughness={1} />
    </mesh>
  )
}

/** Геометрии и материалы объявлены в JSX: R3F освобождает их сам при размонтировании. */
export function SceneMesh({ scene }: { scene: Scene }) {
  return (
    <group>
      {scene.floors?.map((f) => (
        <Floor key={f.room_id} f={f} />
      ))}
      {scene.boxes?.map((b, i) => (
        <BoxMesh key={`${b.kind}-${b.ref}-${i}`} b={b} />
      ))}
    </group>
  )
}
