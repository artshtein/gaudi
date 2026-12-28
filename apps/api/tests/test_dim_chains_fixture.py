"""Размеры в редакторе и на листе одинаковые: общий эталон для pytest и vitest.

Обновить после правки dim_chains: GAUDI_UPDATE_FIXTURES=1 uv run pytest tests/test_dim_chains_fixture.py
"""

import json
import os
from pathlib import Path

import pytest

from app.domain.apartment.model import ApartmentModel
from app.generator.plan.measure import dim_chains

FIXTURES = Path(__file__).resolve().parents[3] / "packages/apartment-schema/fixtures"
CHAINS = FIXTURES / "dim-chains"


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.json")), ids=lambda p: p.stem)
def test_dim_chains_match_shared_fixture(path: Path) -> None:
    model = ApartmentModel.model_validate(json.loads(path.read_text())["model"])
    got = [{"room": c.room_id, "marks": c.marks} for c in dim_chains(model) if c.on_wall]
    target = CHAINS / path.name
    if os.environ.get("GAUDI_UPDATE_FIXTURES"):
        CHAINS.mkdir(exist_ok=True)
        target.write_text(json.dumps(got, ensure_ascii=False) + "\n")
    assert got == json.loads(target.read_text())
