"""Обучение модели сегментации плана (R3, задача 3, D-076).

    uv run --group train python scripts/train_seg.py --epochs 30 --seed 0 \
        --out app/recognition/ml/walls.onnx

Учится только на синтетике `render_sample`: зёрна обучения от 2 000 000 + 10⁸·seed, по
эпохе свои; отложенная синтетика 1 000 000..1 000 499. Случаи набора eval в обучение не
идут. Чекпойнт после каждой эпохи в --work (вне git), `--resume` продолжает с него. В
конце экспорт в ONNX (вход `image` [1,1,H,W] 0..1, выход `logits` [1,4,H,W]) и строка в
eval/seg_train.jsonl.

На GPU (Colab) узкое место отрисовка, а не сеть: `--sheets N --cache DIR` сначала рисует N
листов на диск всеми ядрами, потом эпохи берут из них случайные тайлы с отражениями и
поворотами на 90°. Набор листов и порядок тайлов задаются зерном, как и без кэша.
"""

import argparse
import hashlib
import io
import json
import multiprocessing as mp
import os
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from torch import nn
from torch.nn import functional as F
from torch.utils.data import DataLoader, IterableDataset, get_worker_info

from app.recognition.ml.render import CLASSES, WALL, render_sample

TILE = 384
TILES_PER_RENDER = 8
# доля тайлов у случайного пикселя стены, иначе любой. Было 0,8: сеть почти не видела
# легенду, штамп и пустой лист и метила их стеной (задача 5)
WALL_CENTERED = 0.55
# круг 2: круг 1 красил стеной край бумаги на фото (raster-10) и находил стены на картинке
# без плана
PAPER_EDGE = 0.12
NO_PLAN = 0.04
HELD_OUT = range(1_000_000, 1_000_500)
TRAIN_BASE = 2_000_000
EVAL_LOG = Path(__file__).resolve().parents[1] / "eval" / "seg_train.jsonl"


def block(cin: int, cout: int) -> nn.Sequential:
    return nn.Sequential(
        nn.Conv2d(cin, cout, 3, padding=1, bias=False),
        nn.BatchNorm2d(cout),
        nn.ReLU(inplace=True),
        nn.Conv2d(cout, cout, 3, padding=1, bias=False),
        nn.BatchNorm2d(cout),
        nn.ReLU(inplace=True),
    )


class UNet(nn.Module):
    """U-Net: 4 уровня 16-32-64-128 и дно 256, вход кратен 32 по каждой стороне."""

    def __init__(
        self, widths: tuple[int, ...] = (16, 32, 64, 128), classes: int = len(CLASSES)
    ) -> None:
        super().__init__()
        self.down = nn.ModuleList()
        cin = 1
        for w in widths:
            self.down.append(block(cin, w))
            cin = w
        self.bottom = block(widths[-1], widths[-1] * 2)
        self.up = nn.ModuleList()
        self.dec = nn.ModuleList()
        cin = widths[-1] * 2
        for w in reversed(widths):
            self.up.append(nn.ConvTranspose2d(cin, w, 2, stride=2))
            self.dec.append(block(w * 2, w))
            cin = w
        self.head = nn.Conv2d(widths[0], classes, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        skips = []
        for d in self.down:
            x = d(x)
            skips.append(x)
            x = F.max_pool2d(x, 2)
        x = self.bottom(x)
        for up, dec, skip in zip(self.up, self.dec, reversed(skips), strict=True):
            x = dec(torch.cat([up(x), skip], 1))
        return self.head(x)


def _tiles(seed: int) -> list[tuple[np.ndarray, np.ndarray]]:
    img, label = render_sample(seed)
    return _cut(np.asarray(img), label, np.random.default_rng((seed, 2)))


def _cut(img: np.ndarray, label: np.ndarray, rng) -> list[tuple[np.ndarray, np.ndarray]]:
    a = img
    h, w = a.shape
    if h < TILE or w < TILE:  # маленький лист: дополняем белым
        pa = np.full((max(h, TILE), max(w, TILE)), 255, np.uint8)
        pl = np.zeros(pa.shape, np.uint8)
        pa[:h, :w], pl[:h, :w] = a, label
        a, label, (h, w) = pa, pl, pa.shape
    ys, xs = np.nonzero(label == WALL)
    out = []
    for _ in range(TILES_PER_RENDER):
        if len(ys) and rng.random() < WALL_CENTERED:
            k = int(rng.integers(len(ys)))
            cy = ys[k] + int(rng.integers(-TILE // 2, TILE // 2))
            cx = xs[k] + int(rng.integers(-TILE // 2, TILE // 2))
        else:
            cy, cx = int(rng.integers(h)), int(rng.integers(w))
        y0 = int(np.clip(cy - TILE // 2, 0, h - TILE))
        x0 = int(np.clip(cx - TILE // 2, 0, w - TILE))
        tile = a[y0 : y0 + TILE, x0 : x0 + TILE].astype(np.float32) / 255
        out.append((tile, label[y0 : y0 + TILE, x0 : x0 + TILE]))
    return out


SHUFFLE_BUFFER = 64  # тайлов: пачка собирается из ~16 рендеров, а не из 4 соседних


class Tiles(IterableDataset):
    """Тайлы эпохи: рендеры по зёрнам `seeds`, делятся между воркерами загрузчика. Пачку
    собирает воркер, поэтому тайлы перемешиваются через буфер внутри воркера."""

    def __init__(self, seeds: range) -> None:
        self.seeds = seeds

    def __iter__(self):
        info = get_worker_info()
        seeds = self.seeds if info is None else self.seeds[info.id :: info.num_workers]
        rng = np.random.default_rng((seeds.start, 3))
        buf: list = []
        for s in seeds:
            for a, lab in _tiles(s):
                buf.append(
                    (torch.from_numpy(a.copy())[None], torch.from_numpy(lab.astype(np.int64)))
                )
                if len(buf) >= SHUFFLE_BUFFER:
                    yield buf.pop(int(rng.integers(len(buf))))
        while buf:
            yield buf.pop(int(rng.integers(len(buf))))


def sheets_version() -> str:
    """Хэш кода отрисовки: листы из старой версии нельзя молча брать в новое обучение."""
    ml = Path(__file__).resolve().parents[1] / "app" / "recognition" / "ml"
    code = b"".join((ml / f).read_bytes() for f in ("render.py", "synthplan.py"))
    return hashlib.sha256(code).hexdigest()[:16]


def _cache_sheet(job: tuple[int, str]) -> None:
    seed, folder = job
    path = Path(folder) / f"{seed}.npz"
    if path.exists() or path.with_suffix(".webp").exists():
        return
    img, label = render_sample(seed)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    with tmp.open("wb") as f:
        np.savez_compressed(f, img=np.asarray(img), label=label)
    tmp.replace(path)


def _load_sheet(folder: Path, seed: int) -> tuple[np.ndarray, np.ndarray, bool]:
    """Лист, метка и надо ли портить тайлы: в пачке `seg_pack` шума и JPEG ещё нет."""
    pack = folder / f"{seed}.webp"
    if pack.exists():
        img = np.asarray(Image.open(pack).convert("L"))
        return img, np.asarray(Image.open(pack.with_suffix(".png"))), True
    with np.load(folder / f"{seed}.npz") as z:
        return z["img"], z["label"], False


def _spoil(a: np.ndarray, rng) -> np.ndarray:
    """Шум и JPEG на тайле (яркость 0..1), доли и силы как в `render.random_style`."""
    if rng.random() < 0.5:
        a = np.clip(a + rng.normal(0, rng.uniform(0, 8 / 255), a.shape), 0, 1)
    if rng.random() < 0.4:
        buf = io.BytesIO()
        img = Image.fromarray((a * 255).astype(np.uint8))
        img.save(buf, "JPEG", quality=int(rng.integers(60, 96)))
        a = np.asarray(Image.open(buf)) / 255
    return a.astype(np.float32)


def _paper_edge(a: np.ndarray, label: np.ndarray, rng) -> tuple[np.ndarray, np.ndarray]:
    """Край листа на фото: за косой линией стол или белое поле, метка там фон."""
    n = a.shape[0]
    yy, xx = np.mgrid[0:n, 0:n] - (n - 1) / 2
    ang = rng.integers(4) * np.pi / 2 + np.deg2rad(rng.uniform(-4, 4))
    off = xx * np.cos(ang) + yy * np.sin(ang) > rng.uniform(0.0, 0.42) * n
    paper = rng.uniform(0.75, 1.0)
    beyond = 1.0 if rng.random() < 0.5 else rng.uniform(0.05, 0.9)
    return np.where(off, beyond, a * paper).astype(np.float32), np.where(off, 0, label)


def _no_plan(rng) -> tuple[np.ndarray, np.ndarray]:
    """Кусок картинки без плана: размытые пятна любой крупности, метка фон."""
    k = int(rng.integers(3, 24))
    small = rng.normal(rng.uniform(90, 220), rng.uniform(15, 70), (k, k)).clip(0, 255)
    img = Image.fromarray(small.astype(np.uint8)).resize((TILE, TILE), Image.Resampling.BICUBIC)
    a = np.asarray(img, np.float32) / 255
    return a, np.zeros((TILE, TILE), np.uint8)


def cache_sheets(folder: Path, seeds: range) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    mark = folder / "VERSION"
    if not mark.exists():
        if any(folder.glob("*.webp")) or any(folder.glob("*.npz")):
            raise SystemExit(f"в {folder} листы неизвестной версии отрисовки")
        mark.write_text(sheets_version())
    if mark.read_text() != sheets_version():
        raise SystemExit(f"листы в {folder} нарисованы другой версией render.py")
    ready = {f.stem for f in folder.iterdir() if f.suffix in (".webp", ".npz")}
    if missing := sum(str(s) not in ready for s in seeds):
        print(f"в кэше нет {missing} листов из {len(seeds)}, рисую", flush=True)
    t0 = time.time()
    with mp.get_context("spawn").Pool(os.cpu_count()) as pool:
        jobs = ((s, str(folder)) for s in seeds)
        for i, _ in enumerate(pool.imap_unordered(_cache_sheet, jobs, chunksize=8), 1):
            if i % 500 == 0:
                print(f"листов {i}/{len(seeds)} {time.time() - t0:.0f}s", flush=True)


class CachedTiles(IterableDataset):
    """Тайлы эпохи из листов на диске: `draws` случайных листов, у каждого тайла своя
    ориентация из восьми."""

    def __init__(self, folder: Path, seeds: range, draws: int, epoch: int) -> None:
        self.folder, self.seeds, self.draws, self.epoch = folder, seeds, draws, epoch

    def __iter__(self):
        info = get_worker_info()
        k, n = (0, 1) if info is None else (info.id, info.num_workers)
        rng = np.random.default_rng((self.seeds.start, 4, self.epoch, k))
        buf: list = []
        for _ in range(k, self.draws, n):
            s = self.seeds[int(rng.integers(len(self.seeds)))]
            img, label, clean = _load_sheet(self.folder, s)
            for a, lab in _cut(img, label, rng):
                u = rng.random()
                if u < NO_PLAN:
                    a, lab = _no_plan(rng)
                elif u < NO_PLAN + PAPER_EDGE:
                    a, lab = _paper_edge(a, lab, rng)
                if clean:
                    a = _spoil(a, rng)
                turn = int(rng.integers(4))
                a, lab = np.rot90(a, turn), np.rot90(lab, turn)
                if rng.random() < 0.5:
                    a, lab = a[:, ::-1], lab[:, ::-1]
                buf.append(
                    (torch.from_numpy(a.copy())[None], torch.from_numpy(lab.astype(np.int64)))
                )
                if len(buf) >= SHUFFLE_BUFFER:
                    yield buf.pop(int(rng.integers(len(buf))))
        while buf:
            yield buf.pop(int(rng.integers(len(buf))))


def pick_device() -> torch.device:
    if torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("mps" if torch.backends.mps.is_available() else "cpu")


def steps_per_epoch(renders: int, workers: int, batch: int) -> int:
    """Фактическое число пачек: каждый воркер собирает свои, последняя у него неполная."""
    if workers == 0:
        return -(-renders * TILES_PER_RENDER // batch)
    share = [len(range(i, renders, workers)) * TILES_PER_RENDER for i in range(workers)]
    return sum(-(-n // batch) for n in share)


def _git(*args: str) -> str:
    return subprocess.run(  # noqa: S603 (git с постоянными аргументами)
        [shutil.which("git") or "git", *args], capture_output=True, text=True, check=False
    ).stdout.strip()


def make_schedule(opt, lr: float, epochs: int, per_epoch: int, state: dict | None):
    """Планировщик и число его шагов до конца плана: OneCycle (разгон 5%, косинус) на
    `epochs`; при --resume с меньшим `epochs`, чем в чекпойнте, от текущего шага обучения
    косинус до нуля за оставшиеся эпохи (хвост хранится в чекпойнте, D-076). Продлить план
    через --resume нельзя: OneCycle помнит своё total_steps."""
    if state is None:
        total = epochs * per_epoch
        return (
            torch.optim.lr_scheduler.OneCycleLR(
                opt, max_lr=lr, total_steps=total, pct_start=0.05, anneal_strategy="cos"
            ),
            None,
            total - 1,
        )
    saved = state.get("epochs", 30)
    if epochs > saved:
        raise SystemExit(f"план {saved} эпох продлить до {epochs} через --resume нельзя")
    tail = state.get("tail")
    if tail is not None and epochs != saved:
        raise SystemExit(f"хвост на {saved} эпох уже идёт, сократить до {epochs} нельзя")
    # конструкторы планировщиков переписывают в группах lr, initial_lr, max_lr, min_lr и
    # betas, а load_state_dict планировщика их не возвращает: после сборки группы
    # восстанавливаются из сохранённого оптимизатора (ревью задачи 3)
    if tail is None:
        sched = torch.optim.lr_scheduler.OneCycleLR(
            opt,
            max_lr=lr,
            total_steps=state.get("total_steps") or saved * per_epoch,
            pct_start=0.05,
            anneal_strategy="cos",
        )
        sched.load_state_dict(state["sched"])
        _restore_groups(opt, state)
        if epochs == saved:
            return sched, None, sched.total_steps - 1
        tail = {"lr": sched.get_last_lr()[0], "steps": (epochs - state["epoch"] - 1) * per_epoch}
        for g in opt.param_groups:
            g["lr"] = g["initial_lr"] = tail["lr"]
        cos = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=tail["steps"])
    else:
        cos = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=tail["steps"])
        cos.load_state_dict(state["sched"])
        _restore_groups(opt, state)
    return cos, tail, tail["steps"]


def _restore_groups(opt, state: dict) -> None:
    for g, saved in zip(opt.param_groups, state["opt"]["param_groups"], strict=True):
        for k in ("lr", "betas", "initial_lr", "max_lr", "min_lr"):
            if k in saved:
                g[k] = saved[k]


def loss_fn(logits: torch.Tensor, target: torch.Tensor, weights: torch.Tensor) -> torch.Tensor:
    ce = F.cross_entropy(logits, target, weight=weights)
    p = logits.softmax(1)[:, WALL]
    t = (target == WALL).float()
    dice = 1 - (2 * (p * t).sum() + 1) / (p.sum() + t.sum() + 1)
    return ce + dice


EVAL_TILE = 512
EVAL_OVERLAP = 64


@torch.no_grad()
def predict(model: nn.Module, device: torch.device, a: np.ndarray) -> np.ndarray:
    """Классы пикселей листа тайлами 512 с перекрытием 64, как при выводе в сервисе. Целый
    лист 2600 px за раз раздувает кэш MPS до 12 ГБ, и обучение уходит в своп."""
    h, w = a.shape
    big = np.ones((max(h, EVAL_TILE), max(w, EVAL_TILE)), np.float32)
    big[:h, :w] = a
    hh, ww = big.shape
    out = np.zeros((len(CLASSES), hh, ww), np.float32)
    step = EVAL_TILE - 2 * EVAL_OVERLAP

    def starts(n: int) -> list[int]:
        return sorted({*range(0, n - EVAL_TILE, step), n - EVAL_TILE})

    for y0 in starts(hh):
        for x0 in starts(ww):
            x = torch.from_numpy(big[y0 : y0 + EVAL_TILE, x0 : x0 + EVAL_TILE].copy())
            logits = model(x[None, None].to(device))[0].cpu().numpy()
            # середина тайла; у края листа до края
            ty0 = 0 if y0 == 0 else EVAL_OVERLAP
            tx0 = 0 if x0 == 0 else EVAL_OVERLAP
            out[:, y0 + ty0 : y0 + EVAL_TILE, x0 + tx0 : x0 + EVAL_TILE] = logits[:, ty0:, tx0:]
    return out[:, :h, :w].argmax(0)


@torch.no_grad()
def evaluate(model: nn.Module, device: torch.device, seeds) -> dict[str, float]:
    """IoU по классам на целых листах отложенной синтетики."""
    model.eval()
    inter = np.zeros(len(CLASSES))
    union = np.zeros(len(CLASSES))
    for s in seeds:
        img, label = render_sample(s)
        pred = predict(model, device, np.asarray(img, dtype=np.float32) / 255)
        for c in range(1, len(CLASSES)):
            inter[c] += ((pred == c) & (label == c)).sum()
            union[c] += ((pred == c) | (label == c)).sum()
    model.train()
    if device.type == "mps":
        torch.mps.empty_cache()
    return {
        CLASSES[c]: round(float(inter[c] / max(union[c], 1)), 4) for c in range(1, len(CLASSES))
    }


def class_weights(n: int = 200) -> torch.Tensor:
    """Веса кросс-энтропии: 1/√частоты по 200 рендерам, нормированы на фон."""
    counts = np.zeros(len(CLASSES))
    for s in range(3_000_000, 3_000_000 + n):
        counts += np.bincount(render_sample(s)[1].ravel(), minlength=len(CLASSES))
    w = 1 / np.sqrt(counts / counts.sum())
    return torch.tensor(w / w[0], dtype=torch.float32)


def load_init(model: nn.Module, weights: dict[str, torch.Tensor]) -> None:
    """Веса прошлого круга. Новых классов в его выходном слое нет: арка (круг 3) начинает с
    весов двери, раньше это был один класс."""
    for name in ("head.weight", "head.bias"):
        old, new = weights[name], model.state_dict()[name]
        extra = len(new) - len(old)
        if extra > 0:
            weights = {**weights, name: torch.cat([old, old[-1:].repeat_interleave(extra, 0)])}
    model.load_state_dict(weights)


def export(model: nn.Module, out: Path) -> None:
    model = model.cpu().eval()
    x = torch.ones(1, 1, TILE, TILE)
    torch.onnx.export(
        model,
        (x,),
        str(out),
        input_names=["image"],
        output_names=["logits"],
        dynamic_axes={"image": {2: "h", 3: "w"}, "logits": {2: "h", 3: "w"}},
        opset_version=17,
        dynamo=False,
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--per-epoch", type=int, default=12_000, help="тайлов на эпоху")
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--val", type=int, default=100, help="листов отложенной синтетики за эпоху")
    ap.add_argument("--final", type=int, default=500, help="листов в итоговой проверке")
    ap.add_argument("--work", type=Path, default=Path.home() / ".cache" / "gaudi-seg")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--init", type=Path, help="чекпойнт: взять веса, план обучения новый")
    ap.add_argument("--sheets", type=int, default=0, help="листов в кэше; 0 рисовать на лету")
    ap.add_argument("--cache", type=Path, default=Path("/tmp/seg-sheets"))  # noqa: S108
    ap.add_argument("--log", type=Path, help="куда ещё писать строку журнала (Colab)")
    ap.add_argument("--note", default="")
    args = ap.parse_args()

    torch.manual_seed(args.seed)
    device = pick_device()
    amp = device.type == "cuda"
    scaler = torch.amp.GradScaler("cuda", enabled=amp)
    sheets = range(0)
    if args.sheets:
        base = TRAIN_BASE + args.seed * 100_000_000
        sheets = range(base, base + args.sheets)
        cache_sheets(args.cache, sheets)
    model = UNet().to(device)
    params = sum(p.numel() for p in model.parameters())
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    renders = args.per_epoch // TILES_PER_RENDER
    per_epoch = steps_per_epoch(renders, args.workers, args.batch)
    args.work.mkdir(parents=True, exist_ok=True)
    ckpt = args.work / f"seed{args.seed}.pt"
    # происхождение запуска до обучения: export ниже перезапишет walls.onnx, и дерево
    # станет грязным в любом случае (ревью задачи 3)
    run = {
        # в Colab нет git: коммит передаётся переменной, про чистоту дерева неизвестно
        "commit": os.environ.get("GAUDI_COMMIT") or _git("rev-parse", "--short", "HEAD"),
        "dirty": None if os.environ.get("GAUDI_COMMIT") else bool(_git("status", "--porcelain")),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16],
    }
    runs = [{**run, "from_epoch": 0}]
    # от них зависят данные и шаги планировщика: при --resume должны совпасть
    plan = {k: getattr(args, k) for k in ("sheets", "per_epoch", "batch", "workers", "lr")}
    start, state, init_sha = 0, None, None
    if args.init and not (args.resume and ckpt.exists()):
        load_init(model, torch.load(args.init, map_location=device)["model"])
        init_sha = hashlib.sha256(args.init.read_bytes()).hexdigest()[:16]
    if args.resume and ckpt.exists():
        state = torch.load(ckpt, map_location=device)
        init_sha = state.get("init_sha256")
        model.load_state_dict(state["model"])
        opt.load_state_dict(state["opt"])
        if state.get("scaler"):
            scaler.load_state_dict(state["scaler"])
        start = state["epoch"] + 1
        for k, v in state.get("args", {}).items():
            if v != plan[k]:
                raise SystemExit(f"--resume: {k} был {v}, сейчас {plan[k]}")
        runs = [*state.get("runs", []), {**run, "from_epoch": start}]
    sched, tail, limit = make_schedule(opt, args.lr, args.epochs, per_epoch, state)
    total_steps = getattr(sched, "total_steps", None)
    weights = class_weights(min(200, args.sheets or 200)).to(device)
    print(f"params {params}, device {device}, weights {weights.tolist()}", flush=True)
    t_start = time.time()
    for epoch in range(start, args.epochs):
        t0 = time.time()
        base = TRAIN_BASE + args.seed * 100_000_000 + epoch * renders
        data = (
            CachedTiles(args.cache, sheets, renders, epoch)
            if args.sheets
            else Tiles(range(base, base + renders))
        )
        loader = DataLoader(
            data,
            batch_size=args.batch,
            num_workers=args.workers,
            persistent_workers=False,
            prefetch_factor=4 if args.workers else None,
            pin_memory=amp,
        )
        total, n = 0.0, 0
        for x, y in loader:
            x, y = x.to(device, non_blocking=amp), y.to(device, non_blocking=amp)
            with torch.autocast(device.type, dtype=torch.float16, enabled=amp):
                logits = model(x)
            loss = loss_fn(logits.float(), y, weights)
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            if sched.last_epoch < limit:
                sched.step()
            total, n = total + float(loss), n + 1
        val = evaluate(model, device, HELD_OUT[: args.val])
        torch.save(
            {
                "model": model.state_dict(),
                "opt": opt.state_dict(),
                "sched": sched.state_dict(),
                "scaler": scaler.state_dict(),
                "epoch": epoch,
                "epochs": args.epochs,
                "tail": tail,
                "total_steps": total_steps,
                "runs": runs,
                "args": plan,
                "init_sha256": init_sha,
            },
            ckpt.with_suffix(".tmp"),
        )
        ckpt.with_suffix(".tmp").replace(ckpt)  # обрыв записи не портит чекпойнт
        print(
            f"epoch {epoch} loss {total / max(n, 1):.4f} lr {sched.get_last_lr()[0]:.2e} val {val} {time.time() - t0:.0f}s",
            flush=True,
        )
    final = evaluate(model, device, HELD_OUT[: args.final])
    print(f"held-out {args.final}: {final}", flush=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    export(model, args.out)
    row = {
        "date": datetime.now(UTC).strftime("%Y-%m-%d %H:%M"),
        "commit": runs[0]["commit"],
        "runs": runs,  # по запуску: коммит, грязное ли дерево, хэш скрипта, с какой эпохи
        "seed": args.seed,
        "epochs": args.epochs,
        "per_epoch": args.per_epoch,
        "sheets": args.sheets,
        "render_sha256": sheets_version(),
        "device": torch.cuda.get_device_name() if amp else device.type,
        "params": params,
        "iou": final,
        "minutes": round((time.time() - t_start) / 60, 1),
        "onnx_bytes": args.out.stat().st_size,
        "init_sha256": init_sha,  # от каких весов начали
        "note": args.note,
    }
    if args.out.resolve().is_relative_to(Path(__file__).resolve().parents[1] / "app"):
        with EVAL_LOG.open("a") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    if args.log:
        args.log.write_text(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps(row, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
