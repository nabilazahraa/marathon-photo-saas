"""Small, dependency-free repository and frozen baseline checks."""

import ast
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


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
    for folder in ["apps/api/src", "apps/api/tests", "scripts", "db/migrations"]:
        for path in (ROOT / folder).rglob("*.py"):
            if ".venv" not in path.parts:
                ast.parse(path.read_text(), filename=str(path))
    for path in (ROOT / "apps/api/src").rglob("*.py"):
        source = path.read_text()
        assert "create_all(" not in source and "drop_all(" not in source, "ORM DDL is forbidden"
    print("OK repository conventions and frozen v0.2 baseline")


if __name__ == "__main__":
    main()
