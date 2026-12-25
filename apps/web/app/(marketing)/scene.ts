// Координаты в системе исходных кадров. Слои вырезаны по контурам предметов,
// поэтому пол, окно и стены остаются неподвижными во время сборки.
const width = 1672
const height = 941
const couch =
  "M553 637 Q556 555 617 546 Q665 529 1132 534 L1134 506 L1196 519 L1280 509 L1269 534 Q1445 533 1492 546 Q1560 562 1576 634 Q1646 647 1616 741 Q1596 790 1445 774 Q1133 723 932 735 L644 726 Q545 751 553 637Z"
const lamp = "M1316 0H1319V69 C1533 68 1537 255 1318 256 C1105 254 1099 72 1316 69Z"
const table =
  "M690 707 Q701 694 764 690 L764 688 L777 686 L776 671 L890 665 Q886 644 911 627 L912 614 L934 615 L933 626 Q965 633 954 684 L982 685 L976 664 Q1034 650 1097 664 L1090 687 Q1240 693 1254 710 L1254 738 L1210 749 V819 Q1119 823 1058 805 V756 L916 754 V817 Q833 824 778 805 V750 Q706 740 690 728Z"

function phase(time: number, start: number, end: number) {
  const x = Math.max(0, Math.min(1, (time - start) / (end - start)))
  return x * x * (3 - 2 * x)
}

export function paintScene(
  canvas: HTMLCanvasElement,
  images: HTMLImageElement[],
  t: number,
  showModel = false,
) {
  const ctx = canvas.getContext("2d")
  if (!ctx) return
  const [plan, shell, drawing, finish, sofa, room, rug, unlit, model] = images

  function paint(img: HTMLImageElement, alpha = 1, path?: string, dx = 0, dy = 0) {
    if (!ctx || alpha <= 0) return
    ctx.save()
    ctx.globalAlpha = alpha
    ctx.translate(dx, dy)
    if (path) ctx.clip(new Path2D(path))
    ctx.drawImage(img, 0, 0, width, height)
    ctx.restore()
  }

  if (t <= 1) {
    const volume = showModel ? 1 : phase(t, 0, 0.4)
    paint(plan)
    // Кромка макета повторяет уступ стены над встроенным шкафом.
    paint(model, volume, "M752 36L1190 97L1188 145L1338 167L1331 217L1556 248L1672 250V941H610Z")
    signSheet(ctx)
    paint(shell, phase(t, 0.57, 0.98))
  } else if (t <= 3) {
    // Кромка листа проходит по сцене сначала справа налево, затем обратно.
    const sketch = t <= 2
    paint(sketch ? shell : finish)
    const x = width * (1 - phase(1 - Math.abs(t - 2), 0.08, 0.92))
    paint(drawing, 1, `M${x} 0H1672V941H${x}Z`)
  } else if (t < 4) {
    paint(finish)
    paint(rug, phase(t, 3.04, 3.44))
    const slide = phase(t, 3.26, 3.82)
    paint(sofa, phase(t, 3.26, 3.5), couch, 320 * (1 - slide))
    paint(sofa, phase(t, 3.82, 3.98))
  } else if (t >= 4.99) {
    paint(unlit)
  } else {
    paint(sofa)
    const art = phase(t, 4.02, 4.42)
    paint(room, art, "M714 94H1132V502H714Z", 0, (art - 1) * 55)
    const move = phase(t, 4.14, 4.68)
    paint(room, move, table, 0, (1 - move) * 140)
    const drop = phase(t, 4.32, 4.86)
    paint(room, 1, lamp, 0, (drop - 1) * 260)
    paint(room, phase(t, 4.76, 4.99))
  }
}

// Контур подписи с предоставленного образца, привязан к полю листа.
export function signSheet(ctx: CanvasRenderingContext2D) {
  ctx.save()
  ctx.translate(651, 813)
  ctx.scale(0.4, 0.4)
  ctx.rotate(0.075)
  ctx.strokeStyle = "#392513"
  ctx.lineWidth = 1.6
  ctx.lineCap = "round"
  ctx.lineJoin = "round"
  ctx.stroke(
    new Path2D(
      "M86 46Q76 74 105 53L131 31Q92 90 61 108C39 123 61 70 107 14L74 79L124 48Q137 39 134 50L120 68Q134 66 150 48Q149 63 161 56L179 43Q164 58 164 64L202 44C186 60 196 62 211 48Q221 41 221 52L243 46Q231 53 239 54L259 45Q267 34 287 28C267 69 230 83 251 49Q265 33 273 46Q299 50 266 65Q253 66 264 51L293 25L388 0M222 35Q169 27 88 60Q27 85 1 107Q-5 120 230 61L305 33M121 93Q171 65 212 54L266 49",
    ),
  )
  ctx.restore()
}
