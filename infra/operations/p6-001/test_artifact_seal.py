"""Focused untrusted-archive and image-binding checks; no Docker or AWS calls."""

import copy
import hashlib
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import seal_phase4_artifacts as seal


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


class ArtifactSealTests(unittest.TestCase):
    def setUp(self):
        temporary_root = Path(__file__).resolve().parents[2] / ".tools"
        temporary_root.mkdir(exist_ok=True)
        self.directory = tempfile.TemporaryDirectory(dir=temporary_root)
        self.root = Path(self.directory.name)

        def cleanup():
            self.assertTrue(self.root.resolve().is_relative_to(temporary_root.resolve()))
            self.directory.cleanup()

        self.addCleanup(cleanup)
        self.source = self.root / "source.tar"
        self.source.write_bytes(b"synthetic committed source archive")
        self.archive = self.root / "image.tar"
        self.config = {
            "architecture": "arm64",
            "os": "linux",
            "rootfs": {"diff_ids": ["sha256:" + "1" * 64]},
            "config": {
                "User": "api",
                "Labels": {"org.opencontainers.image.revision": seal.SOURCE_SHA},
                "Cmd": [
                    "uvicorn",
                    "marathon_api.hosted_runtime:create_hosted_app",
                    "--no-access-log",
                    "--no-proxy-headers",
                ],
            },
        }
        self.binding = patch.object(seal, "SOURCE_ARCHIVE_SHA256", seal.file_sha256(self.source))
        self.binding.start()
        self.addCleanup(self.binding.stop)

    def build(self, *, tamper_layer=False, extra=None):
        blobs = {}

        def blob(value, media_type):
            digest = hashlib.sha256(value).hexdigest()
            blobs["blobs/sha256/" + digest] = value
            return {"mediaType": media_type, "digest": "sha256:" + digest, "size": len(value)}

        config = blob(encoded(self.config), "application/vnd.oci.image.config.v1+json")
        layer = blob(b"synthetic layer bytes", "application/vnd.oci.image.layer.v1.tar+gzip")
        manifest = blob(
            encoded(
                {
                    "schemaVersion": 2,
                    "mediaType": "application/vnd.oci.image.manifest.v1+json",
                    "config": config,
                    "layers": [layer],
                }
            ),
            "application/vnd.oci.image.manifest.v1+json",
        )
        if tamper_layer:
            blobs["blobs/sha256/" + layer["digest"][7:]] = b"corrupted layer bytes"
        files = {
            "oci-layout": encoded({"imageLayoutVersion": "1.0.0"}),
            "index.json": encoded({"schemaVersion": 2, "manifests": [manifest]}),
            **blobs,
        }
        with tarfile.open(self.archive, "w") as handle:
            for name, content in files.items():
                member = tarfile.TarInfo(name)
                member.size = len(content)
                handle.addfile(member, io.BytesIO(content))
            if extra:
                member = tarfile.TarInfo(extra)
                member.size = 0
                handle.addfile(member, io.BytesIO())
        return manifest, config

    def test_binds_manifest_and_config_separately(self):
        manifest, config = self.build()
        result = seal.seal_api(self.archive, self.source)
        self.assertEqual(result["imageManifestDigest"], manifest["digest"])
        self.assertEqual(result["imageConfigDigest"], config["digest"])
        self.assertNotEqual(result["imageManifestDigest"], result["imageConfigDigest"])
        self.assertFalse(result["publishedToAws"])

    def test_rejects_modified_layer(self):
        self.build(tamper_layer=True)
        with self.assertRaises(ValueError):
            seal.seal_api(self.archive, self.source)

    def test_rejects_traversal_and_duplicate_names(self):
        for path in ("../escape", "/absolute", "blobs\\escape", "index.json"):
            with self.subTest(path=path):
                self.build(extra=path)
                with self.assertRaises(ValueError):
                    seal.seal_api(self.archive, self.source)

    def test_rejects_wrong_source(self):
        self.build()
        self.source.write_bytes(b"changed source")
        with self.assertRaisesRegex(ValueError, "source_archive_mismatch"):
            seal.seal_api(self.archive, self.source)

    def test_rejects_wrong_platform_root_and_entrypoint(self):
        original = copy.deepcopy(self.config)
        mutations = (
            lambda c: c.update(architecture="amd64"),
            lambda c: c["config"].update(User="root"),
            lambda c: c["config"]["Labels"].update({"org.opencontainers.image.revision": "0" * 40}),
            lambda c: c["config"].update(Cmd=["uvicorn"]),
        )
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                self.config = copy.deepcopy(original)
                mutate(self.config)
                self.build()
                with self.assertRaises(ValueError):
                    seal.seal_api(self.archive, self.source)


if __name__ == "__main__":
    unittest.main()
