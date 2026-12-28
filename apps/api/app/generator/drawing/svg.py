"""Чертёж в SVG (мм на бумаге): превью в админке и тесты."""

from xml.sax.saxutils import escape

from app.generator.drawing.primitives import Circle, Drawing, Line, Path, Poly, Text
from app.generator.drawing.style import style


def _attrs(name: str) -> str:
    st = style(name)
    parts = [
        f'stroke="{st.stroke}"' if st.stroke else 'stroke="none"',
        f'stroke-width="{st.width}"',
        f'fill="{st.fill}"' if st.fill else 'fill="none"',
    ]
    if st.dash:
        parts.append(f'stroke-dasharray="{" ".join(map(str, st.dash))}"')
    return " ".join(parts)


def to_svg(d: Drawing, scale: int) -> str:
    box = d.bbox() or (0, 0, 0, 0)
    w, h = (box[2] - box[0]) / scale, (box[3] - box[1]) / scale

    def x(v: int) -> float:
        return round((v - box[0]) / scale, 3)

    def y(v: int) -> float:
        return round((v - box[1]) / scale, 3)

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.1f}mm" height="{h:.1f}mm" '
        f'viewBox="0 0 {w:.3f} {h:.3f}">'
    ]
    for it in d.items:
        if isinstance(it, Line):
            out.append(
                f'<line x1="{x(it.a[0])}" y1="{y(it.a[1])}" x2="{x(it.b[0])}" y2="{y(it.b[1])}" '
                f"{_attrs(it.style)}/>"
            )
        elif isinstance(it, Poly):
            pts = " ".join(f"{x(p[0])},{y(p[1])}" for p in it.points)
            tag = "polygon" if it.closed else "polyline"
            out.append(f'<{tag} points="{pts}" {_attrs(it.style)}/>')
        elif isinstance(it, Path):
            path_d = " ".join(
                "M " + " L ".join(f"{x(p[0])},{y(p[1])}" for p in ring) + " Z" for ring in it.rings
            )
            out.append(f'<path d="{path_d}" fill-rule="evenodd" {_attrs(it.style)}/>')
        elif isinstance(it, Circle):
            out.append(
                f'<circle cx="{x(it.center[0])}" cy="{y(it.center[1])}" r="{it.r / scale}" '
                f"{_attrs(it.style)}/>"
            )
        elif isinstance(it, Text):
            if it.halo:
                from app.generator.drawing.layout import text_box

                ring = text_box(it, scale).buffer(0.25 * scale, join_style="mitre").exterior.coords
                pts = " ".join(f"{x(round(a))},{y(round(b))}" for a, b in ring)
                out.append(f'<polygon points="{pts}" stroke="none" fill="#ffffff"/>')
            weight = ' font-weight="bold"' if it.bold else ""
            tx, ty = x(it.at[0]), y(it.at[1])
            rot = f' transform="rotate({-it.angle} {tx} {ty})"' if it.angle else ""
            out.append(
                f'<text x="{tx}" y="{ty}" font-family="PT Sans Narrow" '
                f'font-size="{it.size_mm}" text-anchor="{it.anchor}"{weight}{rot}>'
                f"{escape(it.text)}</text>"
            )
    out.append("</svg>")
    return "".join(out)
