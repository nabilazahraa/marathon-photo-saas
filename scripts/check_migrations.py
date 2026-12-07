"""Alembic migration graph check (P4-P6 shared contract), run by check_repo.py in CI.

Fails when a migration number is reused, a SQL file and its revision file do not pair by
name, a revision id does not match its file number, a parent is missing, the graph has
more than one root or head, or the hosted initializer's EXPECTED_HEAD is not the single
head.
"""

import ast
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "db/migrations"
INITIALIZER = ROOT / "apps/api/src/marathon_api/initialize_hosted.py"
NUMBERED = re.compile(r"(\d{4})_[a-z0-9_]+\.(py|sql)")


def _assigned(path: Path, names: set[str]) -> dict[str, object]:
    found: dict[str, object] = {}
    for node in ast.parse(path.read_text(encoding="utf-8"), filename=str(path)).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            target, value = node.target, node.value
        else:
            continue
        if isinstance(target, ast.Name) and target.id in names:
            found[target.id] = ast.literal_eval(value)
    return found


def migration_errors(migrations: Path) -> tuple[list[str], list[str]]:
    """Return (errors, heads) for a migrations folder holding NNNN_*.sql and versions/."""
    errors: list[str] = []
    for folder, suffix in ((migrations, ".sql"), (migrations / "versions", ".py")):
        names = sorted(p.name for p in folder.glob(f"*{suffix}") if p.name != "env.py")
        for name in names:
            if not NUMBERED.fullmatch(name):
                errors.append(f"{folder.name}/{name}: name must be NNNN_lowercase_words{suffix}")
        counts = Counter(name[:4] for name in names if NUMBERED.fullmatch(name))
        for number, count in sorted(counts.items()):
            if count > 1:
                errors.append(f"{folder.name}: migration number {number} is used {count} times")

    sql_stems = {p.stem for p in migrations.glob("*.sql") if NUMBERED.fullmatch(p.name)}
    py_stems = {
        p.stem for p in (migrations / "versions").glob("*.py") if NUMBERED.fullmatch(p.name)
    }
    for stem in sorted(sql_stems ^ py_stems):
        where = "versions/*.py" if stem in sql_stems else "*.sql"
        errors.append(f"{stem}: no matching {where} file (SQL and revision files pair by name)")

    parents: dict[str, str | None] = {}
    for path in sorted((migrations / "versions").glob("*.py")):
        if not NUMBERED.fullmatch(path.name):
            continue
        values = _assigned(path, {"revision", "down_revision"})
        if "revision" not in values or "down_revision" not in values:
            errors.append(f"versions/{path.name}: revision or down_revision assignment not found")
            continue
        revision, parent = values["revision"], values["down_revision"]
        if revision != path.name[:4]:
            errors.append(f"versions/{path.name}: revision must be {path.name[:4]!r}")
            continue
        if parent is not None and not isinstance(parent, str):
            errors.append(f"versions/{path.name}: down_revision must be one revision or None")
            continue
        if revision in parents:
            errors.append(f"versions/{path.name}: revision {revision} is reused")
            continue
        parents[revision] = parent

    for revision, parent in sorted(parents.items()):
        if parent is not None and parent not in parents:
            errors.append(f"revision {revision}: parent {parent} does not exist")
    roots = sorted(r for r, p in parents.items() if p is None)
    if len(roots) != 1:
        errors.append(f"expected one root revision, found {roots}")
    children = Counter(p for p in parents.values() if p is not None)
    for parent, count in sorted(children.items()):
        if count > 1:
            errors.append(f"revision {parent} has {count} children (branched history)")
    heads = sorted(set(parents) - set(children))
    if len(heads) != 1:
        errors.append(f"expected one Alembic head, found {heads}")
    return errors, heads


def main() -> None:
    errors, heads = migration_errors(MIGRATIONS)
    if not errors:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        alembic_heads = ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini"))).get_heads()
        if alembic_heads != heads:
            errors.append(f"Alembic reports heads {alembic_heads}, file check found {heads}")
        expected = _assigned(INITIALIZER, {"EXPECTED_HEAD"}).get("EXPECTED_HEAD")
        if [expected] != heads:
            errors.append(f"initialize_hosted.EXPECTED_HEAD is {expected!r}, head is {heads}")
    if errors:
        sys.exit("Migration check failed:\n" + "\n".join(f"- {e}" for e in errors))
    print(f"OK migrations: one head ({heads[0]}), no reused numbers")


if __name__ == "__main__":
    main()
