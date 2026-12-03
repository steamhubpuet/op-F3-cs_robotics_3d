"""Автотести ЛР1 (виконуються в CI перед злиттям PR, зокрема PR від AI-агента)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "labs" / "lab-01-unit-testing"))
from grading import to_ects  # noqa: E402


@pytest.mark.parametrize("points,expected", [
    (100, ("A", "відмінно")), (90, ("A", "відмінно")), (89, ("B", "добре")),
    (74, ("C", "добре")), (64, ("D", "задовільно")), (60, ("E", "задовільно")),
    (59, ("FX", "незадовільно")), (35, ("FX", "незадовільно")), (0, ("F", "незадовільно")),
])
def test_boundaries(points, expected):
    assert to_ects(points) == expected


@pytest.mark.parametrize("bad", [-1, 101])
def test_out_of_range(bad):
    with pytest.raises(ValueError):
        to_ects(bad)


@pytest.mark.parametrize("bad", [50.5, "90", None, True])
def test_wrong_type(bad):
    with pytest.raises(TypeError):
        to_ects(bad)
