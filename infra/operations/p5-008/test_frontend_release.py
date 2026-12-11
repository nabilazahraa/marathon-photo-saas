"""P5-008 website release tooling tests. No AWS calls: the publisher is a local fake."""

from __future__ import annotations

import io
import json
import shutil
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

import frontend_release as release

ROOT = Path(__file__).resolve().parents[3]
SHA = "a" * 40
REFERENCE = "P5-008-DOWNLOAD-BUTTONS-20261211"


def build_archive(path: Path, extra: dict[str, bytes] | None = None) -> None:
    files = {
        ".amplify/deployment-manifest.json": b'{"version":"1"}',
        ".amplify/compute/default/index.js": b"export const synthetic = true;\n",
        **(extra or {}),
    }
    with tarfile.open(path, "w") as handle:
        for name, body in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(body)
            info.mode = 0o644
            handle.addfile(info, io.BytesIO(body))


class Artifacts(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory)
        build_archive(self.directory / release.ARCHIVE)

    def seal(self) -> dict[str, Any]:
        sealed = release.seal(self.directory / release.ARCHIVE, SHA)
        (self.directory / release.MANIFEST).write_text(json.dumps(sealed))
        return sealed

    def test_seal_binds_archive_zip_and_commit(self) -> None:
        sealed = self.seal()
        self.assertEqual(sealed["schema"], release.SCHEMA)
        self.assertEqual(sealed["sourceSha"], SHA)
        self.assertEqual(
            sealed["archiveSha256"], release.file_sha256(self.directory / release.ARCHIVE)
        )
        self.assertRegex(sealed["deploymentZipSha256"], r"^[0-9a-f]{64}$")
        self.assertFalse(sealed["privateRuntimeSettingsIncluded"])
        self.assertEqual(release.seal(self.directory / release.ARCHIVE, SHA), sealed)
        with self.assertRaisesRegex(ValueError, "source_sha"):
            release.seal(self.directory / release.ARCHIVE, "main")

    def test_verify_refuses_changed_bytes_manifest_or_commit(self) -> None:
        sealed = self.seal()
        self.assertEqual(release.verify(self.directory, SHA), sealed)
        with self.assertRaisesRegex(ValueError, "frontend_source_sha"):
            release.verify(self.directory, "b" * 40)
        for key, value in (
            ("archiveSha256", "0" * 64),
            ("deploymentZipSha256", "0" * 64),
            ("publishedToAws", True),
        ):
            (self.directory / release.MANIFEST).write_text(json.dumps({**sealed, key: value}))
            with self.assertRaisesRegex(ValueError, "frontend_manifest_binding"):
                release.verify(self.directory, SHA)
        (self.directory / release.MANIFEST).write_text(json.dumps({**sealed, "schema": "other"}))
        with self.assertRaisesRegex(ValueError, "frontend_manifest"):
            release.verify(self.directory, SHA)
        self.seal()
        build_archive(self.directory / release.ARCHIVE, {".amplify/extra.js": b"changed"})
        with self.assertRaisesRegex(ValueError, "frontend_manifest_binding"):
            release.verify(self.directory, SHA)

    def test_archive_outside_amplify_is_refused(self) -> None:
        build_archive(self.directory / release.ARCHIVE, {"../escape.js": b"x"})
        with self.assertRaisesRegex(ValueError, "frontend_archive_path"):
            release.seal(self.directory / release.ARCHIVE, SHA)

    def record(self, sealed: dict[str, Any], **changes: str) -> dict[str, str]:
        return {
            "reference": REFERENCE,
            "sourceSha": sealed["sourceSha"],
            "frontendArchiveSha256": sealed["archiveSha256"],
            "frontendZipSha256": sealed["deploymentZipSha256"],
            **changes,
        }

    def test_publish_sends_only_the_recorded_bytes(self) -> None:
        sealed = self.seal()
        fake = mock.Mock(
            return_value={"frontendDeploymentCreated": True, "deploymentId": "abcdefghij"}
        )
        with mock.patch("phase4_publish.publish_frontend", fake):
            result = release.publish("session", self.directory, self.record(sealed))
        self.assertEqual(result["deploymentId"], "abcdefghij")
        fake.assert_called_once_with(
            "session",
            self.directory / release.ARCHIVE,
            sealed["archiveSha256"],
            sealed["deploymentZipSha256"],
        )
        for changes, label in (
            ({"sourceSha": "b" * 40}, "frontend_source_sha"),
            ({"frontendArchiveSha256": "0" * 64}, "frontend_record_binding"),
            ({"frontendZipSha256": "0" * 64}, "frontend_record_binding"),
        ):
            fake.reset_mock()
            with (
                mock.patch("phase4_publish.publish_frontend", fake),
                self.assertRaisesRegex(ValueError, label),
            ):
                release.publish("session", self.directory, self.record(sealed, **changes))
            fake.assert_not_called()


class Record(unittest.TestCase):
    def setUp(self) -> None:
        tools = ROOT / "infra/.tools"
        tools.mkdir(exist_ok=True)
        self.directory = Path(tempfile.mkdtemp(dir=tools))
        self.addCleanup(shutil.rmtree, self.directory)

    def write(self, **changes: Any) -> Path:
        record = {
            "reference": REFERENCE,
            "sourceSha": SHA,
            "frontendArchiveSha256": "1" * 64,
            "frontendZipSha256": "2" * 64,
            **changes,
        }
        path = self.directory / "record.json"
        path.write_text(json.dumps(record))
        return path

    def test_valid_and_invalid_records(self) -> None:
        self.assertEqual(release.load_record(self.write())["reference"], REFERENCE)
        # P4-009 ships its website with this tool (docs/runbooks/p4-009-release.md).
        p4009 = "P4-009-ROSTER-EDITING-20261211"
        self.assertEqual(release.load_record(self.write(reference=p4009))["reference"], p4009)
        for changes, label in (
            ({"reference": "P5-007-DOWNLOAD-ROLE"}, "approval_reference"),
            ({"reference": "P4-008-FACE-SEARCH-1"}, "approval_reference"),
            ({"reference": "P4-009-SHORT"}, "approval_reference"),
            ({"reference": "XP4-009-ROSTER-EDITING-1"}, "approval_reference"),
            ({"reference": "P4-009-ROSTER-EDITING-1 "}, "approval_reference"),
            ({"sourceSha": "abc"}, "record_source_sha"),
            ({"frontendZipSha256": "x"}, "record_digest"),
            ({"extra": "x"}, "record_fields"),
        ):
            with self.assertRaisesRegex(ValueError, label):
                release.load_record(self.write(**changes))

    def test_record_outside_private_tools_refused(self) -> None:
        with tempfile.TemporaryDirectory() as other:
            path = Path(other) / "record.json"
            path.write_text("{}")
            with self.assertRaisesRegex(ValueError, "private_record_path"):
                release.load_record(path)


class Output(unittest.TestCase):
    def run_main(self, error: BaseException) -> dict[str, Any]:
        buffer = io.StringIO()
        with (
            mock.patch.object(release, "main", side_effect=error),
            redirect_stdout(buffer),
            self.assertRaises(SystemExit),
        ):
            release.safe_main()
        result: dict[str, Any] = json.loads(buffer.getvalue())
        return result

    def test_failures_print_only_labels(self) -> None:
        self.assertEqual(
            self.run_main(ValueError("frontend_record_binding"))["label"], "frontend_record_binding"
        )
        self.assertEqual(self.run_main(ValueError("secret s@x.invalid"))["label"], "ValueError")
        failure = mock.Mock(spec=["report"])
        failure.report.return_value = {
            "operation": "amplify.publish",
            "errorCode": "Bad value; x",
            "guard": "frontend_zip_binding",
        }
        error = type("OperationFailure", (Exception,), {"report": lambda self: failure.report()})()
        shown = self.run_main(error)
        self.assertEqual(
            (shown["label"], shown["operation"], shown["errorCode"], shown["guard"]),
            ("operation_failed", "amplify.publish", None, "frontend_zip_binding"),
        )


if __name__ == "__main__":
    unittest.main()
