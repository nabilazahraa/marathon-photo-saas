"""Exercise the same validator used by the repository/CI check."""

import runpy
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
validate = runpy.run_path(str(ROOT / "scripts/check_repo.py"))["validate_task"]


def test_all_task_records_are_valid():
    for path in sorted((ROOT / "tasks").glob("*.yaml")):
        validate(path)


@pytest.mark.parametrize(
    "source,error",
    [
        ("id: P2-002\ntitle: Migration 0002: unsafe title\n", yaml.YAMLError),
        ("id: P2-002\ntitle: {nested: mapping}\n", AssertionError),
        ("id: P2-003\ntitle: Wrong id\n", AssertionError),
        ("id: P2-002\ntitle: ''\n", AssertionError),
    ],
)
def test_invalid_task_records_fail(tmp_path, source, error):
    path = tmp_path / "P2-002.yaml"
    path.write_text(source, encoding="utf-8")
    with pytest.raises(error):
        validate(path)


def test_quoted_colon_title_is_valid(tmp_path):
    path = tmp_path / "P2-002.yaml"
    path.write_text('id: P2-002\ntitle: "Migration 0002: valid title"\n', encoding="utf-8")
    validate(path)
