"""Build evidence for locally produced CI artifacts; no AWS publication."""

import argparse
import base64
import hashlib
import json
import subprocess
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

from runtime import ROOT, read, require, sha, write_new


def git(*args):
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


def source_inventory():
    require(
        not git("status", "--porcelain", "--untracked-files=all"), "clean_exact_source_required"
    )
    entries = git("ls-files", "-z").split("\0")
    return {name: sha(ROOT / name) for name in entries if name and (ROOT / name).is_file()}


def seal(args):
    directory = args.artifacts.resolve()
    image_id = (directory / "api.image-id.txt").read_text("ascii").strip()
    require(image_id.startswith("sha256:") and len(image_id) == 71, "image_id_format")
    archive = directory / "api.docker.tar"
    with tarfile.open(archive, "r") as handle:
        descriptions = json.load(handle.extractfile("manifest.json"))
        require(len(descriptions) == 1, "single_api_image_required")
        config_name = descriptions[0]["Config"]
        config = handle.extractfile(config_name).read()
        require("sha256:" + hashlib.sha256(config).hexdigest() == image_id, "image_archive_binding")
        configuration = json.loads(config)
        require(
            configuration["architecture"] == "arm64" and configuration["os"] == "linux",
            "image_architecture",
        )
        require(configuration["config"].get("User") == "api", "nonroot_api_image")
    worker = directory / "worker/worker.zip"
    description = read(directory / "worker/manifest.json")
    require(
        sha(worker) == description["zip_sha256"]
        and description["architecture"] == "arm64"
        and description["python"] == "3.13",
        "worker_manifest_binding",
    )
    with zipfile.ZipFile(worker) as handle:
        names = handle.namelist()
        require("index.py" in names and len(names) == len(set(names)), "worker_archive_entries")
        require(
            all(
                not PurePosixPath(name).is_absolute()
                and "\\" not in name
                and ":" not in name
                and ".." not in PurePosixPath(name).parts
                and not any(
                    part in {".aws", ".git", ".env", "node_modules"}
                    for part in PurePosixPath(name).parts
                )
                for name in names
            ),
            "worker_archive_paths",
        )
    files = source_inventory()
    result = {
        "schema": "marathon-photo/stage3-runtime-artifacts/v1",
        "source_commit": git("rev-parse", "HEAD"),
        "source_tree": git("rev-parse", "HEAD^{tree}"),
        "files_sha256": files,
        "architecture": "linux/arm64",
        "python": "3.13.9",
        "api_image_id": image_id,
        "api_archive_sha256": sha(archive),
        "worker_zip_sha256": sha(worker),
        "worker_code_sha256_base64": base64.b64encode(
            hashlib.sha256(worker.read_bytes()).digest()
        ).decode(),
        "worker_manifest_sha256": sha(directory / "worker/manifest.json"),
        "published_to_aws": False,
        "processing_enabled": False,
        "registry_digest_requires_approved_publication_readback": True,
    }
    write_new(directory / "release-manifest.json", result)
    print(
        json.dumps(
            {
                "runtime_artifacts_sealed": True,
                "release_manifest_sha256": sha(directory / "release-manifest.json"),
            }
        )
    )


def verify(args):
    directory = args.artifacts.resolve()
    require(
        sha(directory / "release-manifest.json") == args.manifest_sha256,
        "artifact_manifest_changed",
    )
    manifest = read(directory / "release-manifest.json")
    require(
        sha(directory / "api.docker.tar") == manifest["api_archive_sha256"], "api_archive_changed"
    )
    require(
        sha(directory / "worker/worker.zip") == manifest["worker_zip_sha256"],
        "worker_archive_changed",
    )
    print(json.dumps({"runtime_artifacts_verified": True, "aws_calls": False}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("seal", "verify"):
        p = sub.add_parser(name)
        p.add_argument("--artifacts", type=Path, required=True)
        if name == "verify":
            p.add_argument("--manifest-sha256", required=True)
    args = parser.parse_args()
    try:
        (seal if args.command == "seal" else verify)(args)
    except Exception:
        print(json.dumps({"artifact_verification_stopped": True}))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
