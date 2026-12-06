"""Portable, fail-closed Stage 3 command and evidence helpers."""

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

ACCOUNT = "089296488629"
REGION = "us-east-1"
ROOT = Path(__file__).resolve().parents[2]


class Stop(RuntimeError):
    """Source-defined diagnostic label; never provider prose."""


def require(value, label):
    if not value:
        raise Stop(label)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_new(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(value, indent=2) + "\n")


class Aws:
    def __init__(self, profile, executable=None, allowed=()):
        self.executable = executable or shutil.which("aws")
        require(bool(self.executable), "aws_cli_required_supply_aws_exe_or_path")
        require(bool(re.fullmatch(r"[A-Za-z0-9_.@+-]{1,128}", profile)), "profile_label")
        require(
            not any(key.startswith("AWS_ENDPOINT_URL") for key in os.environ), "endpoint_override"
        )
        self.profile = profile
        self.allowed = set(allowed)

    def call(self, service, operation, *arguments):
        require((service, operation) in self.allowed, "operation_not_in_approved_stage")
        result = subprocess.run(
            [
                self.executable,
                service,
                operation,
                *map(str, arguments),
                "--profile",
                self.profile,
                "--region",
                REGION,
                "--output",
                "json",
                "--no-cli-pager",
                "--cli-connect-timeout",
                "5",
                "--cli-read-timeout",
                "30",
            ],
            capture_output=True,
            text=True,
            timeout=50,
            env=dict(
                os.environ,
                AWS_MAX_ATTEMPTS="1",
                AWS_IGNORE_CONFIGURED_ENDPOINT_URLS="true",
                AWS_PAGER="",
                AWS_CLI_AUTO_PROMPT="off",
            ),
        )
        if result.returncode:
            match = re.search(r"An error occurred \(([A-Za-z0-9_.-]+)\)", result.stderr)
            code = match[1] if match else "cli_or_session_unavailable"
            raise Stop(operation.replace("-", "_") + "_" + code)
        return json.loads(result.stdout) if result.stdout.strip() else {}

    def identity(self):
        value = self.call("sts", "get-caller-identity")
        require(value["Account"] == ACCOUNT, "aws_account_binding")
        return value["Arn"]


def verified_files(manifest, root):
    root = Path(root).resolve()
    for name, expected in manifest["files_sha256"].items():
        path = (root / name).resolve()
        require(
            path.is_relative_to(root) and path.is_file() and sha(path) == expected,
            "sealed_file_changed",
        )


def approval(reference, operator, verifier):
    require(
        bool(re.fullmatch(r"[A-Za-z0-9_.:/-]{8,160}", reference))
        and not reference.startswith("PENDING"),
        "owner_approval_reference_required",
    )
    require(
        all(re.fullmatch(r"[A-Za-z0-9_.-]{2,64}", item) for item in (operator, verifier))
        and operator.casefold() != verifier.casefold(),
        "distinct_attended_labels_required",
    )
