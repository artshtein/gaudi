"""Отрисовка обучающих образцов (R3, задача 2)."""

from dataclasses import replace

import numpy as np

from app.recognition.ml.render import (
    ARCH,
    BG,
    CLASSES,
    DOOR,
    WALL,
    WALL_STYLES,
    WINDOW,
    _Canvas,
    _fixed_poly,
    _unit,
    random_style,
    render,
    render_sample,
)
from app.recognition.ml.synthplan import GLAZED_MIN, random_plan


def _clean(seed: int, **kw):
    """Стиль без порчи и помех: заливка, тонкие линии светлые."""
    st = random_style(np.random.default_rng((seed, 1)))
    base = dict(
        walls="fill",
        wall_ink=0,
        fixed_style="fill",
        finish_mm=0.0,
        window_frame=False,
        quarter_mm=0.0,
        fence_thin=False,
        dark_furniture=0.0,
        line_ink=200,
        clutter=0.0,
        sheet=False,
        degrade=False,
        rotate_deg=0.0,
        paper=255,
        vignette=0.0,
        blur=0.0,
        noise=0.0,
        jpeg=0,
        mm_per_px=8.0,
        part_walls="",
        outline_ink=0,
        seams=False,
        floor_hatch=0.0,
        leaf="arc",
        opening_text=0.0,
        shaft_mark=False,
        callouts=0.0,
        window_niche=False,
        balcony_lines=True,
        leaf_ink=0,
    )
    base.update(kw)
    return replace(st, **base)


def test_label_matches_walls():
    """Без порчи пиксели «стена» в метке на картинке тёмные: метка и рисунок совпадают."""
    for seed in range(6):
        img, label = render(random_plan(seed), _clean(seed), np.random.default_rng(seed))
        a = np.asarray(img)
        assert a.shape == label.shape
        wall = label == WALL
        assert (a[wall] < 128).mean() >= 0.97, seed
        # и наоборот: тёмная заливка почти вся размечена стеной (кроме шахт и колонн,
        # откосов и полотен дверей)
        dark = a < 40
        assert wall[dark].mean() >= 0.8, seed


def _iou(label: np.ndarray, img) -> float:
    wall, dark = label == WALL, np.asarray(img) < 100
    return float((wall & dark).sum() / (wall | dark).sum())


def test_label_follows_rotation():
    """С поворотом 2° метка «стена» совпадает с тёмными пикселями почти как без поворота, и
    любой сдвиг метки на пиксель совпадает хуже. Центр масс не годится: его смещают откосы и
    полотна дверей."""
    for seed in range(4):
        m = random_plan(seed).model_copy(update={"fixed": []})  # шахты тёмные, но не стена
        flat = _iou(*reversed(render(m, _clean(seed), np.random.default_rng(seed))))
        st = _clean(seed, degrade=True, rotate_deg=2.0)
        img, label = render(m, st, np.random.default_rng(seed))
        rot = _iou(label, img)
        assert flat >= 0.9 and rot >= flat - 0.015, (seed, flat, rot)
        # на пиксель в любую сторону не лучше (контур ±outline/2 вокруг грани симметричен,
        # поэтому бывает равенство), а в среднем хуже
        shifted = [_iou(np.roll(label, k, ax), img) for k, ax in ((1, 0), (-1, 0), (1, 1), (-1, 1))]
        assert max(shifted) <= rot + 1e-9 and np.mean(shifted) < rot, (seed, shifted, rot)


def _edge_errors(seed: int, mmpp: float) -> list[float]:
    """Где метка «стена» меняется на фон поперёк наружной стены, минус точная грань в px."""
    m = random_plan(seed).model_copy(update={"fixed": []})
    st = _clean(seed, mm_per_px=mmpp)
    cv = _Canvas(m, st, np.random.default_rng(seed))
    _, label = render(m, st, np.random.default_rng(seed))
    wall = label == WALL
    errs = []
    for w in m.walls:
        horiz = w.start.y == w.end.y
        if w.kind != "exterior" or not (horiz or w.start.x == w.end.x):
            continue
        a, b = sorted((w.start.x, w.end.x) if horiz else (w.start.y, w.end.y))
        if b - a < 1500:
            continue
        for k in range(1, 8):
            t = a + (b - a) * (0.2 + 0.6 * k / 8)
            if horiz:
                c = int(cv.px(t, w.start.y, ss=1)[0])
                lo = cv.px(t, w.start.y - w.thickness / 2, ss=1)[1]
                hi = cv.px(t, w.start.y + w.thickness / 2, ss=1)[1]
                line = wall[:, c]
            else:
                c = int(cv.px(w.start.x, t, ss=1)[1])
                lo = cv.px(w.start.x - w.thickness / 2, t, ss=1)[0]
                hi = cv.px(w.start.x + w.thickness / 2, t, ss=1)[0]
                line = wall[c, :]
            mid = int((lo + hi) / 2)
            if not line[mid]:
                continue  # проём
            r0 = mid
            while r0 > 0 and line[r0 - 1]:
                r0 -= 1
            r1 = mid
            while r1 + 1 < len(line) and line[r1 + 1]:
                r1 += 1
            for e in (r0 - lo, r1 + 1 - hi):
                if abs(e) < 1.5:  # дальше упирается поперечная стена
                    errs.append(e)
    return errs


def test_label_subpixel_edges():
    """Грань стены в метке без систематического сдвига. Ошибка одной грани равномерна в
    ±0,5 px (квантование), среднее по планам не больше 0,1 px. Без SS у метки было +0,4,
    без поправки на заливку PIL от floor до floor включительно было -0,6."""
    errs = []
    for seed, mmpp in ((0, 5.0), (0, 13.0), (2, 8.0), (3, 11.0), (5, 6.0), (7, 9.0)):
        e = _edge_errors(seed, mmpp)
        assert len(e) >= 20, (seed, mmpp)
        assert abs(float(np.mean(e))) <= 0.2, (seed, mmpp, np.mean(e))
        assert float(np.abs(e).max()) <= 0.75, (seed, mmpp)
        errs += e
    assert abs(float(np.mean(errs))) <= 0.1, np.mean(errs)


def test_styles_cover():
    styles = [random_style(np.random.default_rng((s, 1))) for s in range(100)]
    assert {s.walls for s in styles} == set(WALL_STYLES)
    hatch = [abs(s.hatch_deg) for s in styles]
    assert min(hatch) >= 30 and max(hatch) <= 60
    assert min(hatch) < 35 and max(hatch) > 55
    assert any(s.degrade for s in styles) and not all(s.degrade for s in styles)
    for flag in ("window_frame", "quarter_mm", "fence_thin", "dark_furniture", "finish_mm"):
        on = sum(bool(getattr(s, flag)) for s in styles)
        assert 10 <= on <= 60, (flag, on)
    mm = [s.mm_per_px for s in styles]
    assert min(mm) < 5 and max(mm) > 12


def test_fixed_not_wall():
    """Шахты и колонны нарисованы, но в метке это фон (так в эталонах набора)."""
    checked = 0
    for seed in range(40):
        m = random_plan(seed)
        boxes = [_fixed_poly(f) for f in m.fixed]
        if not boxes:
            continue
        st = _clean(seed)
        cv = _Canvas(m, st, np.random.default_rng(seed))
        img, label = render(m, st, np.random.default_rng(seed))
        a = np.asarray(img)
        for b in boxes:
            x0, y0, x1, y1 = b.bounds
            px0, py0 = cv.px(x0, y0, ss=1)
            px1, py1 = cv.px(x1, y1, ss=1)
            sl = np.s_[int(py0) + 2 : int(py1) - 1, int(px0) + 2 : int(px1) - 1]
            if label[sl].size == 0:
                continue
            assert (label[sl] == BG).all(), seed
            assert (a[sl] < 128).mean() > 0.9, seed  # а на картинке залито
            checked += 1
    assert checked >= 10


def test_render_deterministic():
    a, la = render_sample(3)
    b, lb = render_sample(3)
    assert a.tobytes() == b.tobytes() and la.tobytes() == lb.tobytes()
    assert set(np.unique(la)) <= set(range(len(CLASSES)))


def _classes_at(m, label, cv) -> list[tuple[str, int, int]]:
    """Тип, ширина и класс метки в середине каждого проёма."""
    walls = {w.id: w for w in m.walls}
    out = []
    for o in m.openings:
        w = walls[o.wall_id]
        ux, uy, _ = _unit(w)
        t = o.offset + o.width / 2
        x, y = cv.px(w.start.x + ux * t, w.start.y + uy * t, ss=1)
        out.append((o.type, o.width, int(label[int(y), int(x)])))
    return out


def test_opening_classes():
    """Проём с полотном «дверь», без полотна «арка», остекление лоджии во всю ширину «окно»:
    на листе оно нарисовано как окно."""
    seen = set()
    plans = {s: random_plan(s) for s in range(200)}
    glazed = [
        s
        for s, m in plans.items()
        if any(o.type == "balcony_door" and o.width > GLAZED_MIN for o in m.openings)
    ]
    for seed in [*range(15), *glazed[:5]]:
        m = plans[seed]
        for leaf in ("arc", "none"):
            st = _clean(seed, leaf=leaf, balcony_lines=False)
            cv = _Canvas(m, st, np.random.default_rng(seed))
            _, label = render(m, st, np.random.default_rng(seed))
            for typ, width, cls in _classes_at(m, label, cv):
                if typ == "window" or (typ == "balcony_door" and width > GLAZED_MIN):
                    want = WINDOW
                elif typ == "arch" or leaf == "none":
                    want = ARCH
                else:
                    want = DOOR
                assert cls == want, (seed, leaf, typ, width)
                seen.add((typ, want))
    assert {("arch", ARCH), ("door", DOOR), ("balcony_door", WINDOW)} <= seen
