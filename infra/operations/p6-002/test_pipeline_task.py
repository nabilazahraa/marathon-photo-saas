"""Unit tests of the private migration entry point's bindings and output. No AWS, no database."""

from __future__ import annotations

import importlib.util
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]


def load(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/stage3/{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


task = load("pipeline_migration_task")
pipeline = load("pipeline_migration")
DIGEST = "sha256:" + "a" * 64


def metadata(**changes: Any) -> dict[str, Any]:
    value = {
        "Cluster": task.CLUSTER,
        "Family": task.FAMILY,
        "TaskARN": "arn:aws:ecs:us-east-1:089296488629:task/marathon-photo-dev/" + "b" * 32,
        "Containers": [{"Name": "api", "Image": f"{task.REPOSITORY}@{DIGEST}"}],
    }
    value.update(changes)
    return value


class Bindings(unittest.TestCase):
    def test_image_digest_of_the_api_container(self) -> None:
        self.assertEqual(task.image_digest(metadata()), DIGEST)
        for changes in (
            {"Cluster": "arn:aws:ecs:us-east-1:089296488629:cluster/other"},
            {"Family": "marathon-photo-dev-worker"},
            {"Containers": [{"Name": "api", "Image": task.REPOSITORY + ":latest"}]},
            {"Containers": [{"Name": "api", "Image": "public.ecr.aws/x/y@" + DIGEST}]},
            {"Containers": []},
        ):
            with self.assertRaises(ValueError):
                task.image_digest(metadata(**changes))

    def test_only_fixed_labels_booleans_and_revisions_are_printed(self) -> None:
        result = {
            "pipelineMigrationCompleted": True,
            "imageDigest": DIGEST,
            "fromRevision": "0024",
            "toRevision": "0090",
            "applied": ["0090"],
            "catalog_verified": True,
            "dsn": "postgresql://secret",
            "toRevisionExtra": "x",
        }
        out = io.StringIO()
        with mock.patch.object(task, "run", lambda: result), redirect_stdout(out):
            self.assertEqual(task.main(), 0)
        printed = json.loads(out.getvalue())
        self.assertNotIn("dsn", printed)
        self.assertNotIn("toRevisionExtra", printed)
        self.assertEqual(printed["applied"], ["0090"])

    def test_failures_print_a_label_never_a_message(self) -> None:
        for error, label in (
            (ValueError("recent_restorable_backup_required"), "recent_restorable_backup_required"),
            (
                ValueError("password=hunter2 in message"),
                "pipeline_migration_failed_inspect_without_retry",
            ),
            (RuntimeError("anything"), "pipeline_migration_failed_inspect_without_retry"),
        ):
            out = io.StringIO()

            def fail(error: BaseException = error) -> None:
                raise error

            with mock.patch.object(task, "run", fail), redirect_stdout(out):
                self.assertEqual(task.main(), 1)
            printed = json.loads(out.getvalue())
            self.assertEqual(printed, {"pipelineMigrationCompleted": False, "label": label})


class Specs(unittest.TestCase):
    def write(self, root: Path, value: Any) -> None:
        (root / "db/migrations/specs").mkdir(parents=True, exist_ok=True)
        (root / "db/migrations/specs/0090.json").write_text(json.dumps(value))

    def test_spec_validation(self) -> None:
        import tempfile

        good = {
            "revision": "0090",
            "newRoles": ["marathon_x"],
            "definers": [],
            "newTables": ["x_rows"],
            "definerFunctions": {"marathon.f(uuid)": "marathon_x"},
        }
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            self.write(root, good)
            self.assertEqual(pipeline.load_spec(root, "0090"), good)
            for change, label in (
                ({"extra": 1}, "migration_spec_fields"),
                ({"revision": "0091"}, "migration_spec_revision"),
                ({"newRoles": ["postgres"]}, "migration_spec_roles"),
                ({"newRoles": ["marathon_x", "marathon_x"]}, "migration_spec_roles"),
                ({"definers": ["marathon_x"]}, "migration_spec_role_overlap"),
                ({"newTables": ["Bad Name"]}, "migration_spec_tables"),
                ({"definerFunctions": {"public.f()": "marathon_x"}}, "migration_spec_functions"),
                (
                    {"definerFunctions": {"marathon.f()": "marathon_other"}},
                    "migration_spec_functions",
                ),
            ):
                self.write(root, {**good, **change})
                with self.assertRaisesRegex(ValueError, f"^{label}$"):
                    pipeline.load_spec(root, "0090")
            self.write(root, good)
            (root / "db/migrations/specs/0091.json").write_text(
                json.dumps(
                    {
                        **good,
                        "revision": "0091",
                        "newRoles": [],
                        "definerFunctions": {"marathon.f(uuid)": "marathon_x"},
                    }
                )
            )
            with self.assertRaisesRegex(ValueError, "^migration_spec_functions$"):
                pipeline.combined(root, ["0090", "0091"])
            (root / "db/migrations/specs/0091.json").write_text(
                json.dumps(
                    {
                        **good,
                        "revision": "0091",
                        "newRoles": [],
                        "definers": ["marathon_x"],
                        "newTables": [],
                        "definerFunctions": {"marathon.f(uuid)": "marathon_x"},
                    }
                )
            )
            with self.assertRaisesRegex(ValueError, "^migration_spec_function_twice$"):
                pipeline.combined(root, ["0090", "0091"])
            (root / "db/migrations/specs/0090.json").unlink()
            with self.assertRaisesRegex(ValueError, "^migration_spec_missing$"):
                pipeline.load_spec(root, "0090")


if __name__ == "__main__":
    unittest.main()
