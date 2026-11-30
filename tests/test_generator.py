"""Tests for the synthetic data generator."""

import pytest
from openpyxl import load_workbook

from scripts.generate_synthetic_data import generate


def read_values(folder):
    """Read all cell values. File bytes differ because Excel stores timestamps."""
    values = {}
    for path in sorted(folder.glob("*.xlsx")):
        workbook = load_workbook(path)
        values[path.name] = {
            sheet.title: list(sheet.iter_rows(values_only=True)) for sheet in workbook
        }
    return values


def test_same_seed_creates_same_values(tmp_path):
    for name in ("a", "b"):
        generate(tmp_path / name, tmp_path / f"{name}.csv", seed=7, rows_per_file=20)

    first = read_values(tmp_path / "a")
    assert len(first) == 60
    assert first == read_values(tmp_path / "b")
    assert (tmp_path / "a.csv").read_text() == (tmp_path / "b.csv").read_text()


def test_generator_does_not_overwrite_files_by_default(tmp_path):
    existing = tmp_path / "raw" / "L1_2026-W37.xlsx"
    existing.parent.mkdir()
    existing.write_text("keep me")

    with pytest.raises(FileExistsError):
        generate(existing.parent, tmp_path / "errors.csv", rows_per_file=20)

    assert existing.read_text() == "keep me"
