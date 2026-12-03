"""Locked Python 3.13/Linux ARM64 worker ZIP; no AWS operations or credentials.

Refuse an existing destination. Requirements carry uv.lock hashes; uv accepts
Linux binary wheels only. ZIP metadata is fixed so identical inputs produce
identical archives. Never include the workspace, .env or Windows virtualenv.
"""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def verify_ca(root: Path) -> Path:
    ca = root / "certs/rds-global-bundle.pem"
    expected = (root / "certs/rds-global-bundle.sha256").read_text("ascii").strip()
    if hashlib.sha256(ca.read_bytes()).hexdigest() != expected:
        raise ValueError("certificate_hash_mismatch")
    return ca


def deterministic_zip(source: Path, destination: Path) -> str:
    total = 0
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_STORED) as archive:
        for path in sorted(source.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(source)
            if path.is_symlink() or "__pycache__" in relative.parts or path.suffix == ".pyc":
                raise ValueError("unreviewed_package_entry")
            data = path.read_bytes()
            total += len(data)
            if total > 250 * 1024 * 1024:
                raise ValueError("worker_package_too_large")
            info = zipfile.ZipInfo(relative.as_posix(), date_time=(2020, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    return hashlib.sha256(destination.read_bytes()).hexdigest()


def build(destination: Path, uv: str) -> dict[str, str]:
    if destination.exists():
        raise ValueError("destination_exists")
    ca = verify_ca(ROOT)
    destination.mkdir(parents=True)
    requirements = destination / "requirements.txt"
    subprocess.run(
        [
            uv,
            "export",
            "--project",
            str(ROOT / "apps/api"),
            "--locked",
            "--no-dev",
            "--no-emit-project",
            "--format",
            "requirements-txt",
            "--output-file",
            str(requirements),
        ],
        check=True,
        capture_output=True,
    )
    target = destination / "asset"
    subprocess.run(
        [
            uv,
            "pip",
            "install",
            "--python",
            sys.executable,
            "--require-hashes",
            "--only-binary=:all:",
            "--python-platform",
            "aarch64-manylinux_2_28",
            "--python-version",
            "3.13",
            "--target",
            str(target),
            "-r",
            str(requirements),
        ],
        check=True,
        capture_output=True,
    )
    for path in sorted((ROOT / "apps/api/src/marathon_api").rglob("*.py")):
        relative = path.relative_to(ROOT / "apps/api/src")
        output = target / relative
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    (target / "index.py").write_bytes(
        (ROOT / "apps/api/src/marathon_api/worker/index.py").read_bytes().replace(b"\r\n", b"\n")
    )
    (target / "certs").mkdir()
    shutil.copyfile(ca, target / "certs/global-bundle.pem")
    # Installers create host-specific entry-point scripts which Lambda does not use.
    scripts = target / "bin"
    if scripts.exists():
        # This is a known child in a newly-created, never-reused destination.
        for path in scripts.iterdir():
            if not path.is_file() or path.is_symlink():
                raise ValueError("unexpected_wheel_script")
            path.unlink()
        scripts.rmdir()
    # Installed RECORD hashes can encode host-specific console-script shebangs.
    # Lambda needs METADATA/WHEEL for versions, not pip's installation inventory.
    for record in sorted(target.glob("*.dist-info/RECORD")):
        record.unlink()
    for metadata in ("uv_cache.json", "uv_build.json"):
        for path in sorted(target.glob("*.dist-info/" + metadata)):
            path.unlink()
    for library in target.rglob("*.so"):
        header = library.read_bytes()[:20]
        if header[:4] != b"\x7fELF" or int.from_bytes(header[18:20], "little") != 183:
            raise ValueError("worker_native_architecture_mismatch")
    manifest = {
        "python": "3.13",
        "architecture": "arm64",
        "handler": "index.handler",
        "lock_sha256": hashlib.sha256(
            (ROOT / "apps/api/uv.lock").read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest(),
        "ca_sha256": hashlib.sha256(ca.read_bytes()).hexdigest(),
        "zip_sha256": deterministic_zip(target, destination / "worker.zip"),
    }
    (destination / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", "utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--uv", default=shutil.which("uv"))
    args = parser.parse_args()
    try:
        if not args.uv:
            raise ValueError("uv_unavailable")
        manifest = build(args.output.resolve(), args.uv)
    except Exception:
        print("worker_package_failed")
        return 1
    print(json.dumps(manifest))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
