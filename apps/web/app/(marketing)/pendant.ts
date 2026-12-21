// Подвес расположен выше кадра. Размеры в координатах исходной фотографии.
const pivotX = 1317
const pivotY = -132
const length = 294
const radius = 161
const halfHeight = 93

function createPendant(room: HTMLImageElement) {
  const paper = document.createElement("canvas")
  paper.width = 2 * radius
  paper.height = 2 * halfHeight
  const surface = paper.getContext("2d", { willReadFrequently: true })!
  surface.drawImage(
    room,
    pivotX - radius,
    pivotY + length - halfHeight,
    paper.width,
    paper.height,
    0,
    0,
    paper.width,
    paper.height,
  )
  const texture = surface.getImageData(0, 0, paper.width, paper.height).data
  const pixels = surface.createImageData(paper.width, paper.height)

  // Проекция видимой половины эллипсоида. При движении к зрителю
  // смещаются и рёбра бумаги, и блик от окна справа.
  function project(pitch: number, angle: number) {
    const c = Math.cos(pitch),
      d = Math.sin(pitch)
    for (let y = 0; y < paper.height; y++) {
      const v = (y + 0.5 - halfHeight) / halfHeight
      for (let x = 0; x < paper.width; x++) {
        const u = (x + 0.5 - radius) / radius
        const squared = 1 - u * u - v * v
        if (squared <= 0) continue
        const depth = Math.sqrt(squared)
        const sy = halfHeight + (v * c - depth * d) * (halfHeight - 3)
        const sx = radius + u * (radius - 4)
        const offset = 4 * (Math.floor(sy) * paper.width + Math.floor(sx))
        const frac = sy % 1
        const idx = 4 * (y * paper.width + x)
        const light = 1 + angle * (u * 0.32 + depth * 0.45)
        for (let i = 0; i < 3; i++) {
          pixels.data[idx + i] =
            light *
            (texture[offset + i] * (1 - frac) + texture[offset + 4 * paper.width + i] * frac)
        }
        pixels.data[idx + 3] = Math.min(255, squared * 13200)
      }
    }
    surface.putImageData(pixels, 0, 0)
  }

  return function draw(ctx: CanvasRenderingContext2D, seconds: number) {
    // Затухающий маятник с периодом около двух секунд.
    const amplitude = seconds < 8 ? Math.exp(-seconds * 0.46) : 0
    const angle = 0.087 * amplitude * Math.sin(seconds * 3.1)
    const pitch = 0.047 * amplitude * Math.sin(seconds * 3.45)
    project(pitch, angle)
    ctx.save()
    ctx.translate(pivotX, pivotY)
    ctx.rotate(angle)
    ctx.strokeStyle = "#251a0e"
    ctx.lineWidth = 2
    ctx.beginPath()
    ctx.moveTo(0, 0)
    ctx.lineTo(0, length - halfHeight + 1)
    ctx.stroke()
    ctx.translate(0, length)
    const projectedHeight = Math.hypot(halfHeight * Math.cos(pitch), radius * Math.sin(pitch))
    ctx.drawImage(paper, -radius, -projectedHeight, 2 * radius, 2 * projectedHeight)
    ctx.restore()
    return angle
  }
}

export function playPendant(
  ctx: CanvasRenderingContext2D,
  room: HTMLImageElement,
  background: HTMLImageElement,
  light?: HTMLElement,
) {
  const draw = createPendant(room)
  const start = performance.now()
  let frame = 0
  function tick(now: number) {
    const seconds = (now - start) / 1000
    // Обновляем только участок вокруг лампы. В конце возвращаем исходный плафон.
    const moving = seconds < 8
    ctx.drawImage(moving ? background : room, 1100, 0, 430, 300, 1100, 0, 430, 300)
    const angle = moving ? draw(ctx, seconds) : 0
    if (light) light.style.transform = "rotate(" + angle + "rad)"
    if (moving) frame = requestAnimationFrame(tick)
  }
  tick(start)
  return () => cancelAnimationFrame(frame)
}
