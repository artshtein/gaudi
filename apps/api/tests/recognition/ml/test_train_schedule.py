"""Планировщик обучения при --resume (R3, ревью задачи 3). Нужен torch из группы train,
без него тест пропускается (CI ставит только dev)."""

import importlib.util
import math
from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "train_seg.py"


def _module():
    spec = importlib.util.spec_from_file_location("train_seg", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _opt():
    return torch.optim.AdamW([torch.nn.Parameter(torch.zeros(1))], lr=1e-3)


def _run(mod, opt, sched, limit, epochs_from, epochs_to, per_epoch, lrs):
    for _ in range(epochs_from, epochs_to):
        for _ in range(per_epoch):
            opt.step()
            if sched.last_epoch < limit:
                sched.step()
            lrs.append(sched.get_last_lr()[0])


def _resume(mod, state, epochs, per):
    """Как main: оптимизатор из чекпойнта, потом планировщик. Шаг идёт с lr и betas групп,
    поэтому они должны совпасть с сохранёнными, а не с тем, что поставил конструктор."""
    opt = _opt()
    opt.load_state_dict(state["opt"])
    sched, tail, limit = mod.make_schedule(opt, 1e-3, epochs, per, state)
    saved = state["opt"]["param_groups"][0]
    g = opt.param_groups[0]
    assert g["betas"] == saved["betas"]
    if tail is None or state.get("tail") is not None:
        assert g["lr"] == pytest.approx(saved["lr"])
    else:
        assert g["lr"] == pytest.approx(tail["lr"])
    return opt, sched, tail, limit


def _state(opt, sched, tail, epoch, epochs):
    return {
        "opt": opt.state_dict(),
        "sched": sched.state_dict(),
        "epoch": epoch,
        "epochs": epochs,
        "tail": tail,
        "total_steps": getattr(sched, "total_steps", None),
    }


def test_tail_survives_second_resume():
    """План 30 эпох, на эпохе 12 сокращён до 20, на эпохе 16 ещё один --resume: шаг
    обучения идёт по одному косинусу от точки сокращения до нуля."""
    mod = _module()
    per = 10
    opt = _opt()
    sched, tail, limit = mod.make_schedule(opt, 1e-3, 30, per, None)
    lrs: list[float] = []
    _run(mod, opt, sched, limit, 0, 12, per, lrs)
    state = _state(opt, sched, tail, 11, 30)
    lr0 = lrs[-1]

    opt, sched, tail, limit = _resume(mod, state, 20, per)
    assert tail == {"lr": pytest.approx(lr0), "steps": 8 * per}
    tail_lrs: list[float] = []
    _run(mod, opt, sched, limit, 12, 16, per, tail_lrs)
    state = _state(opt, sched, tail, 15, 20)

    opt, sched, tail2, limit = _resume(mod, state, 20, per)
    assert tail2 == tail
    _run(mod, opt, sched, limit, 16, 20, per, tail_lrs)

    want = [lr0 * (1 + math.cos(math.pi * k / (8 * per))) / 2 for k in range(1, 8 * per + 1)]
    assert tail_lrs == pytest.approx(want, rel=1e-6, abs=1e-12)


def test_resume_same_plan_keeps_onecycle():
    mod = _module()
    per = 10
    opt = _opt()
    sched, _, limit = mod.make_schedule(opt, 1e-3, 6, per, None)
    ref: list[float] = []
    _run(mod, opt, sched, limit, 0, 6, per, ref)

    opt = _opt()
    sched, tail, limit = mod.make_schedule(opt, 1e-3, 6, per, None)
    got: list[float] = []
    _run(mod, opt, sched, limit, 0, 3, per, got)
    state = _state(opt, sched, tail, 2, 6)
    opt, sched, tail, limit = _resume(mod, state, 6, per)
    assert tail is None
    _run(mod, opt, sched, limit, 3, 6, per, got)
    assert got == pytest.approx(ref)


def test_cannot_extend_plan():
    mod = _module()
    opt = _opt()
    sched, tail, _ = mod.make_schedule(opt, 1e-3, 6, 10, None)
    with pytest.raises(SystemExit):
        mod.make_schedule(_opt(), 1e-3, 8, 10, _state(opt, sched, tail, 2, 6))


def test_steps_per_epoch_counts_partial_batches(monkeypatch):
    """8 воркеров по 375 рендеров: 1500 тайлов, 93 полных пачки и одна на 12."""
    mod = _module()
    monkeypatch.setattr(mod, "TILES_PER_RENDER", 4)
    assert mod.steps_per_epoch(3000, 8, 16) == 8 * 94
    assert mod.steps_per_epoch(3000, 0, 16) == 750


def test_cannot_shorten_running_tail():
    """Хвост уже идёт на 20 эпох: сокращение до 18 оборвало бы его на lr больше нуля."""
    mod = _module()
    per = 10
    opt = _opt()
    sched, tail, limit = mod.make_schedule(opt, 1e-3, 30, per, None)
    _run(mod, opt, sched, limit, 0, 12, per, [])
    opt, sched, tail, limit = _resume(mod, _state(opt, sched, tail, 11, 30), 20, per)
    _run(mod, opt, sched, limit, 12, 14, per, [])
    with pytest.raises(SystemExit):
        _resume(mod, _state(opt, sched, tail, 13, 20), 18, per)


def test_paper_edge_is_background():
    """За краем листа на фото стен нет: метка там фон, а лист внутри не меняет меток."""
    mod = _module()
    a, lab = np.full((512, 512), 0.9, np.float32), np.ones((512, 512), np.uint8)
    for seed in range(20):
        b, out = mod._paper_edge(a, lab, np.random.default_rng(seed))
        off = out == 0
        assert 0.02 < off.mean() < 0.6
        assert (out[~off] == 1).all() and b.shape == a.shape and b.min() >= 0 and b.max() <= 1


def test_no_plan_tile():
    mod = _module()
    a, lab = mod._no_plan(np.random.default_rng(0))
    assert a.shape == lab.shape == (mod.TILE, mod.TILE)
    assert a.dtype == np.float32 and not lab.any() and a.std() > 0.02


def test_walls_reach_tile_edge():
    """Стена бывает и у самого края тайла: на границе тайлов сеть её теряла (круг 1)."""
    mod = _module()
    img = np.full((3000, 3000), 255, np.uint8)
    label = np.zeros((3000, 3000), np.uint8)
    label[1490:1510, 1490:1510] = mod.WALL
    rng = np.random.default_rng(0)
    centers = []
    for _ in range(200):
        for _, lab in mod._cut(img, label, rng):
            if (lab == mod.WALL).any():
                centers.append(np.nonzero(lab)[0].mean())
    assert min(centers) < 40 and max(centers) > mod.TILE - 40


def test_init_from_four_classes():
    """Круг 3 добавил класс «арка»: веса круга 2 подходят, арка начинает с двери."""
    mod = _module()
    old = mod.UNet(classes=4).state_dict()
    model = mod.UNet()
    mod.load_init(model, old)
    head = model.head.weight
    assert len(head) == 5
    assert torch.equal(head[:4], old["head.weight"]) and torch.equal(head[4], head[3])
