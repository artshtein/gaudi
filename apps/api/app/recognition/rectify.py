"""Выравнивание перспективы снимка плана (SPEC 6.2).

Стены идут по двум направлениям, и на снимке под углом линии каждого сходятся в точку. Обе
точки схода считаются по направлениям краёв (взвешенные наименьшие квадраты, выбросы гаснут),
по ним лист возвращается в вид сверху. Пропорции листа берутся из угла обзора камеры телефона.
"""

from collections.abc import Sequence
from math import hypot

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

WORK_PX = 1400
EDGE_MIN = 20.0  # слабее это шум бумаги
EDGES_MIN = 2000  # краёв одного направления меньше: судить не по чему
FAMILY_DEG = 25.0  # дальше от оси это уже не стена этого направления
RESIDUALS_DEG = (8.0, 4.0, 2.0, 1.0, 1.0, 0.5, 0.5, 0.5)  # допуск сужается от шага к шагу
STARTS = (0.0, 0.12, -0.12, 0.25, -0.25, 0.37, -0.37)  # сход линий: 0 параллельны
EDGES_MAX = 8000
SUPPORT_DEG = 1.5
SUPPORT_MIN = 0.25  # такая доля краёв должна сойтись в точку: остальное мебель и текст
GAIN = 1.3  # со сходом краёв объяснено больше, чем параллельными линиями, хотя бы во столько раз
FOCAL = 26 / 43.27  # основная камера телефона, 26 мм в пересчёте на кадр 35 мм; доля диагонали
MIN_DIFF_DEG = 1.5  # на столько расходятся линии у противоположных краёв; меньше не трогаем
MAX_DIFF_DEG = 40.0
MAX_GROWTH = 2.5  # лист растянуло сильнее: снимок негодный
PAPER_PX = 400
PAPER_WINDOW = 25  # окно шире самой толстой стены на уменьшенном листе
PAPER_WHITE = 262.0  # чуть выше белого: шум бумаги тоже уходит в белое

Matrix = np.ndarray


def apply(m: Matrix, pts: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    p = np.c_[np.array(pts, float), np.ones(len(pts))] @ m.T
    return [(float(x), float(y)) for x, y in p[:, :2] / p[:, 2:]]


def warp(img: Image.Image, m: Matrix, size: tuple[int, int], paper: int = 255) -> Image.Image:
    """m переводит точки исходника в точки результата, поля цвета бумаги."""
    inv = np.linalg.inv(m)
    inv /= inv[2, 2]
    fill = paper if img.mode == "L" else (paper,) * len(img.getbands())
    return img.transform(
        size,
        Image.Transform.PERSPECTIVE,
        tuple(inv.flatten()[:8]),
        Image.Resampling.BICUBIC,
        fillcolor=fill,
    )


def _residual(rows: np.ndarray, v: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """Угол между краем и направлением на точку схода, градусы."""
    d = np.hypot(v[0] - v[2] * pts[:, 0], v[1] - v[2] * pts[:, 1])
    return np.degrees(np.abs(rows @ v) / np.maximum(d, 1e-9))


def _vanishing(
    pts: np.ndarray, normals: np.ndarray, mag: np.ndarray, axis: tuple[int, int]
) -> np.ndarray | None:
    """Точка схода (однородная) семейства линий: n·(v - p) = 0 для каждого края."""
    if len(pts) < EDGES_MIN:
        return None
    every = max(1, len(pts) // EDGES_MAX)
    pts, normals, mag = pts[::every], normals[::every], mag[::every]
    rows = np.c_[normals, -(normals * pts).sum(1)]
    total = mag.sum()

    def fit(v: np.ndarray, n: int = 3) -> tuple[float, np.ndarray]:
        for tol in RESIDUALS_DEG:
            # делим на расстояние до точки схода: невязка в углах, иначе точку тянет внутрь листа
            far = np.hypot(v[0] - v[2] * pts[:, 0], v[1] - v[2] * pts[:, 1])
            w = mag / (1 + (_residual(rows, v, pts) / tol) ** 2) ** 2 / np.maximum(far, 1e-3) ** 2
            r = rows[:, :n]
            v = np.append(np.linalg.eigh((r * w[:, None]).T @ r)[1][:, 0], [0.0] * (3 - n))
        return float(mag[_residual(rows, v, pts) < SUPPORT_DEG].sum() / total), v

    # от параллельных линий до сильного схода в обе стороны: один старт застревает
    tried = [fit(np.array([*axis, c], float)) for c in STARTS]
    good, v = max(tried, key=lambda t: t[0])
    even, u = fit(np.array([*axis, 0], float), 2)
    if good < even * GAIN:  # сход почти ничего не объясняет: линии параллельны
        good, v = even, u
    return v if good >= SUPPORT_MIN else None


def _spread(v: np.ndarray, a: tuple[float, float], b: tuple[float, float]) -> float:
    """На сколько градусов расходятся линии семейства у двух противоположных краёв."""
    da, db = (v[:2] - v[2] * np.array(p) for p in (a, b))
    cos = abs(da @ db) / max(hypot(*da) * hypot(*db), 1e-9)
    return float(np.degrees(np.arccos(min(cos, 1.0))))


def find(img: Image.Image) -> tuple[Matrix, tuple[int, int]] | None:
    """Преобразование снимка в вид сверху и новый размер; None, если перекоса нет."""
    small = img.convert("L")
    small.thumbnail((WORK_PX, WORK_PX))
    w, h = small.size
    a = ndi.gaussian_filter(np.asarray(small).astype(float), 1.0)
    gx, gy = ndi.sobel(a, 1) / 8, ndi.sobel(a, 0) / 8
    mag = np.hypot(gx, gy)
    ys, xs = np.nonzero(mag > EDGE_MIN)
    m = mag[ys, xs]
    normals = np.c_[gx[ys, xs], gy[ys, xs]] / m[:, None]
    half = max(w, h) / 2
    pts = np.c_[xs - w / 2, ys - h / 2] / half
    lim = np.sin(np.radians(FAMILY_DEG))
    level, plumb = np.abs(normals[:, 0]) < lim, np.abs(normals[:, 1]) < lim
    v1 = _vanishing(pts[level], normals[level], m[level], (1, 0))
    v2 = _vanishing(pts[plumb], normals[plumb], m[plumb], (0, 1))
    if v1 is None or v2 is None:
        return None
    ex, ey = w / 2 / half, h / 2 / half
    diff = max(_spread(v1, (0, -ey), (0, ey)), _spread(v2, (-ex, 0), (ex, 0)))
    if not MIN_DIFF_DEG <= diff <= MAX_DIFF_DEG:
        return None

    # столбцы: образы осей листа и его середины; длина осей из угла обзора
    f = FOCAL * hypot(w, h) / half
    unit = [v / np.linalg.norm(v / np.array([f, f, 1])) for v in (v1, v2)]
    u1, u2 = unit[0] * np.sign(unit[0][0]), unit[1] * np.sign(unit[1][1])
    flat = np.linalg.inv(np.c_[u1, u2, [0, 0, f]])
    k = half * img.width / w
    full = flat @ np.array([[1 / k, 0, -ex], [0, 1 / k, -ey], [0, 0, 1.0]])
    full = np.diag([k * f, k * f, 1.0]) @ (full / full[2, 2])

    corners = [(0, 0), (img.width, 0), (img.width, img.height), (0, img.height)]
    if (np.c_[np.array(corners, float), np.ones(4)] @ full[2] <= 0).any():
        return None
    c = apply(full, corners)
    x0, y0 = min(p[0] for p in c), min(p[1] for p in c)
    nw, nh = max(p[0] for p in c) - x0, max(p[1] for p in c) - y0
    if max(nw / img.width, nh / img.height) > MAX_GROWTH:
        return None
    # точек столько же, сколько в снимке: дальний край растянут, новых подробностей там нет
    z = min(1.0, ((img.width * img.height) / (nw * nh)) ** 0.5)
    shift = np.array([[z, 0, -x0 * z], [0, z, -y0 * z], [0, 0, 1.0]])
    return shift @ full, (round(nw * z), round(nh * z))


def whiten(img: Image.Image) -> Image.Image:
    """Бумага становится белой по всему листу: тень и серый тон уходят. Без этого косая граница
    между бумагой и белыми полями выглядит как стена."""
    small = img.convert("L")
    small.thumbnail((PAPER_PX, PAPER_PX))
    paper = ndi.grey_closing(np.asarray(small).astype(float), (PAPER_WINDOW, PAPER_WINDOW))
    paper = ndi.gaussian_filter(paper, PAPER_WINDOW / 8)
    tone = Image.fromarray(paper.astype(np.float32)).resize(img.size, Image.Resampling.BILINEAR)
    gain = PAPER_WHITE / np.maximum(np.asarray(tone), 1.0)
    a = np.asarray(img).astype(np.float32)
    out = np.clip(a * (gain if a.ndim == 2 else gain[..., None]), 0, 255)
    return Image.fromarray(out.astype(np.uint8))


def rectify(img: Image.Image) -> Image.Image | None:
    """Снимок (L или RGB), приведённый к виду сверху на белом фоне; None, если он и так ровный
    или не выправляется."""
    found = find(img)
    return warp(whiten(img), *found) if found else None
