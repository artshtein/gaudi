"""Отрисовка обучающих образцов (R3, задача 2)."""

from dataclasses import replace

import numpy as np

from app.recognition.ml.render import (
    BG,
    CLASSES,
    WALL,
    WALL_STYLES,
    _Canvas,
    _fixed_poly,
    random_style,
    render,
    render_sample,
)
from app.recognition.ml.synthplan import random_plan


def _clean(seed: int, **kw):
    """Стиль без порчи и помех: заливка, тонкие линии светлые."""
    st = random_style(np.random.default_rng((seed, 1)))
    base = dict(
        walls="fill",
        wall_ink=0,
        fixed_style="fill",
        finish_mm=0.0,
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
        for shift, axis in ((1, 0), (-1, 0), (1, 1), (-1, 1)):
            assert _iou(np.roll(label, shift, axis), img) < rot, (seed, shift, axis)


def test_styles_cover():
    styles = [random_style(np.random.default_rng((s, 1))) for s in range(100)]
    assert {s.walls for s in styles} == set(WALL_STYLES)
    hatch = [abs(s.hatch_deg) for s in styles]
    assert min(hatch) >= 30 and max(hatch) <= 60
    assert min(hatch) < 35 and max(hatch) > 55
    assert any(s.degrade for s in styles) and not all(s.degrade for s in styles)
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
