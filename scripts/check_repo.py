"""Repository, task YAML and frozen baseline checks (use the locked API environment)."""

import ast
import hashlib
import json
import runpy
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def validate_task(path: Path) -> None:
    task = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(task, dict), f"Task must be a YAML mapping: {path.name}"
    assert task.get("id") == path.stem, f"Task id must match filename: {path.name}"
    assert isinstance(task.get("title"), str) and task["title"].strip(), (
        f"Task title must be a nonempty string: {path.name}"
    )


def main() -> None:
    required = [
        "AGENTS.md",
        "CLAUDE.md",
        "README.md",
        ".python-version",
        "apps/api/uv.lock",
        ".env.example",
        "docker-compose.yml",
        "docs/exec-plans/phase-1-progress.md",
        "docs/exec-plans/phase-2-progress.md",
    ]
    for name in required:
        assert (ROOT / name).is_file(), f"Missing {name}"
    assert "@AGENTS.md" in (ROOT / "CLAUDE.md").read_text()
    assert (ROOT / ".python-version").read_text().strip() == "3.13"
    frozen = json.loads((ROOT / "docs/database/baseline-sha256.json").read_text())
    for name, digest in frozen.items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, (
            f"Frozen file changed: {name}"
        )
    for path in sorted((ROOT / "tasks").glob("*.yaml")):
        validate_task(path)
    for folder in ["apps/api/src", "apps/api/tests", "scripts", "db/migrations"]:
        for path in (ROOT / folder).rglob("*.py"):
            if ".venv" not in path.parts:
                ast.parse(path.read_text(), filename=str(path))
    for path in (ROOT / "apps/api/src").rglob("*.py"):
        source = path.read_text()
        assert "create_all(" not in source and "drop_all(" not in source, "ORM DDL is forbidden"
    runpy.run_path(str(ROOT / "scripts/check_migrations.py"))["main"]()
    print("OK repository conventions, task YAML and frozen v0.2 baseline")


if __name__ == "__main__":
    main()
