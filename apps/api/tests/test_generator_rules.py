import pytest

from app.generator.rules import iter_leaves, load_rules, rule

NAMES = ["electric", "placement", "needs"]


@pytest.mark.parametrize("name", NAMES)
def test_every_number_has_source(name: str) -> None:
    leaves = list(iter_leaves(load_rules(name)))
    assert leaves
    for path, leaf in leaves:
        assert str(leaf.get("source", "")).strip(), f"{name}.{path}: нет source"
        assert "value" in leaf, f"{name}.{path}: нет value"


def test_rule_lookup() -> None:
    assert rule("electric", "socket.default_h") == 300
    assert rule("placement", "passage.min") == 600
    assert rule("needs", "furniture.bed_double") == [1600, 2000, 1000]


def test_unknown_path_is_clear_error() -> None:
    with pytest.raises(KeyError, match=r"electric\.socket\.nope"):
        rule("electric", "socket.nope")
