"use client"

import { OrbitControls } from "@react-three/drei"
import { Canvas, useFrame, useThree } from "@react-three/fiber"
import { useEffect, useMemo, useRef, useState } from "react"
import { Vector3 } from "three"

import { Button } from "@/components/ui/button"

import { cameraPreset, type Scene } from "./convert"
import { SceneMesh } from "./scene-mesh"

type Preset = ReturnType<typeof cameraPreset>
type Controls = {
  target: Vector3
  update: () => void
  addEventListener: (e: "start", f: () => void) => void
  removeEventListener: (e: "start", f: () => void) => void
}
const FLY_MS = 400
const LABELS = { top: "Сверху", entrance: "От входа" } as const

/** nonce: повторное нажатие на активный пресет возвращает камеру, которую покрутили. */
function Rig({ preset, nonce }: { preset: Preset; nonce: number }) {
  const { camera } = useThree()
  const controls = useThree((s) => s.controls) as unknown as Controls | null
  const fly = useRef<{ t0: number; from: Vector3; to: Vector3; fromT: Vector3; toT: Vector3 }>(null)
  const target = useRef(new Vector3())
  // пользователь взялся за камеру: пролёт отменяется, управление у OrbitControls
  useEffect(() => {
    if (!controls) return
    const stop = () => (fly.current = null)
    controls.addEventListener("start", stop)
    return () => controls.removeEventListener("start", stop)
  }, [controls])
  useEffect(() => {
    fly.current = {
      t0: performance.now(),
      from: camera.position.clone(),
      to: new Vector3(...preset.position),
      fromT: controls ? controls.target.clone() : new Vector3(...preset.target),
      toT: new Vector3(...preset.target),
    }
  }, [preset, nonce, camera, controls])
  // вертикальный fov: на узком экране шире, иначе из прихожей виден только коридор стены
  const { size } = useThree()
  useEffect(() => {
    if (!("fov" in camera)) return
    camera.fov = size.width < size.height ? 70 : 50
    camera.updateProjectionMatrix()
  }, [camera, size.width, size.height])
  useFrame(() => {
    const f = fly.current
    if (!f) return
    const k = Math.min(1, (performance.now() - f.t0) / FLY_MS)
    const e = 1 - (1 - k) ** 3
    camera.position.lerpVectors(f.from, f.to, e)
    target.current.lerpVectors(f.fromT, f.toT, e)
    if (controls) {
      controls.target.copy(target.current)
      controls.update()
    } else camera.lookAt(target.current)
    if (k >= 1) fly.current = null
  })
  return null
}

export function Viewer3D({ scene }: { scene: Scene }) {
  const cams = scene.cameras ?? []
  const [name, setName] = useState<"top" | "entrance">("top")
  const [nonce, setNonce] = useState(0)
  const cam = cams.find((c) => c.name === name) ?? cams[0]
  // пресет меняется только со сменой камеры: лишний рендер не запускает пролёт заново
  const preset = useMemo(() => cameraPreset(cam), [cam])
  const size = Math.max(scene.bounds.x1 - scene.bounds.x0, scene.bounds.z1 - scene.bounds.z0)
  return (
    <div className="space-y-3">
      <div className="flex gap-2" role="group" aria-label="Вид камеры">
        {cams.map((c) => (
          <Button
            key={c.name}
            variant={c.name === name ? "default" : "outline"}
            size="sm"
            aria-pressed={c.name === name}
            onClick={() => {
              setName(c.name)
              setNonce((n) => n + 1)
            }}
          >
            {LABELS[c.name]}
          </Button>
        ))}
      </div>
      <div
        role="img"
        aria-label="3D-вид квартиры"
        className="h-[58vh] min-h-[360px] w-full sm:h-[70vh] sm:min-h-[420px] overflow-hidden rounded-xl border bg-[#f4f2ee]"
      >
        <Canvas
          camera={{
            position: preset.position,
            fov: 50,
            near: 0.05,
            far: Math.max(100, size / 100),
          }}
          dpr={[1, 2]}
        >
          <ambientLight intensity={1.4} />
          <hemisphereLight args={["#ffffff", "#d8cfc4", 0.8]} />
          <directionalLight position={[10, 20, 5]} intensity={1.2} />
          <SceneMesh scene={scene} />
          <OrbitControls makeDefault minPolarAngle={0.01} maxPolarAngle={Math.PI / 2 - 0.05} />
          <Rig preset={preset} nonce={nonce} />
        </Canvas>
      </div>
    </div>
  )
}
