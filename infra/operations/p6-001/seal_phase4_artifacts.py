"""Seal a native CI-built OCI image without a Docker daemon or AWS access."""

from __future__ import annotations

import argparse
import hashlib
import json
import tarfile
from pathlib import Path, PurePosixPath

SOURCE_SHA = "ba196f696d20f092024ed5a1fff34964c851cf1c"
SOURCE_ARCHIVE_SHA256 = "0181b2917d01c5ace7e5e61ceaa36040194675d4d7fecc24fbad4a2910f4ad4a"


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def require(value: object, label: str) -> None:
    if not value:
        raise ValueError(label)


def seal_api(archive: Path, source_archive: Path) -> dict[str, object]:
    require(file_sha256(source_archive) == SOURCE_ARCHIVE_SHA256, "source_archive_mismatch")
    with tarfile.open(archive, "r") as handle:
        members = handle.getmembers()
        names = [member.name for member in members]
        require(len(names) == len(set(names)), "duplicate_archive_members")
        for member in members:
            path = PurePosixPath(member.name)
            require(
                not path.is_absolute() and ".." not in path.parts and "\\" not in member.name,
                "unsafe_archive_path",
            )
            require(member.isdir() or member.isfile(), "unsafe_archive_entry_type")

        def small_json(name: str) -> dict:
            member = handle.getmember(name)
            require(member.isfile() and member.size <= 1024 * 1024, "metadata_size")
            stream = handle.extractfile(member)
            require(stream is not None, "metadata_unavailable")
            return json.load(stream)

        def verify_blob(descriptor: dict) -> str:
            digest = descriptor.get("digest", "")
            require(
                digest.startswith("sha256:")
                and len(digest) == 71
                and all(char in "0123456789abcdef" for char in digest[7:]),
                "digest_format",
            )
            name = "blobs/sha256/" + digest[7:]
            member = handle.getmember(name)
            require(member.isfile() and member.size == descriptor["size"], "blob_size")
            stream = handle.extractfile(member)
            require(stream is not None, "blob_unavailable")
            actual = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                actual.update(chunk)
            require(actual.hexdigest() == digest[7:], "blob_digest_mismatch")
            return name

        require(small_json("oci-layout")["imageLayoutVersion"] == "1.0.0", "oci_layout")
        index = small_json("index.json")
        require(
            index["schemaVersion"] == 2 and len(index["manifests"]) == 1, "single_image_required"
        )
        descriptor = index["manifests"][0]
        require(
            descriptor["mediaType"] == "application/vnd.oci.image.manifest.v1+json",
            "image_manifest_type",
        )
        manifest = small_json(verify_blob(descriptor))
        require(
            manifest["schemaVersion"] == 2 and manifest["mediaType"] == descriptor["mediaType"],
            "manifest_schema",
        )
        require(
            manifest["config"]["mediaType"] == "application/vnd.oci.image.config.v1+json",
            "image_config_type",
        )
        configuration = small_json(verify_blob(manifest["config"]))
        require(
            configuration["architecture"] == "arm64" and configuration["os"] == "linux",
            "image_platform",
        )
        require(configuration["config"]["User"] == "api", "nonroot_image_required")
        require(
            configuration["config"]["Labels"]["org.opencontainers.image.revision"] == SOURCE_SHA,
            "image_source_label",
        )
        command = configuration["config"]["Cmd"]
        require(
            "marathon_api.hosted_runtime:create_hosted_app" in command
            and "--no-access-log" in command
            and "--no-proxy-headers" in command,
            "hosted_entrypoint",
        )
        require(len(configuration["rootfs"]["diff_ids"]) == len(manifest["layers"]), "layer_count")
        for layer in manifest["layers"]:
            require(
                layer["mediaType"] == "application/vnd.oci.image.layer.v1.tar+gzip", "layer_type"
            )
            verify_blob(layer)
    return {
        "schema": "marathon-photo/phase4-api-artifact/v1",
        "sourceSha": SOURCE_SHA,
        "sourceArchiveSha256": SOURCE_ARCHIVE_SHA256,
        "architecture": "linux/arm64",
        "imageManifestDigest": descriptor["digest"],
        "imageConfigDigest": manifest["config"]["digest"],
        "archiveSha256": file_sha256(archive),
        "layerCount": len(manifest["layers"]),
        "publishedToAws": False,
        "publication": (
            "Future approved registry upload must preserve these manifest bytes and digest"
        ),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--source-archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = seal_api(args.archive, args.source_archive)
    args.output.write_bytes((json.dumps(result, indent=2) + "\n").encode())
    print(json.dumps(result))
