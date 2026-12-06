"""Portable offline release/approval transport checks; no AWS or database access."""

import hashlib
import io
import json
import sys
import tarfile
import time
import zipfile
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import authority as a
import release_artifacts as artifacts
import runtime as r


def test_runtime_rejects_unapproved_operation(monkeypatch):
    monkeypatch.delenv("AWS_ENDPOINT_URL", raising=False)
    client = r.Aws("synthetic", "unused", {("sts", "get-caller-identity")})
    with pytest.raises(r.Stop, match="operation_not_in_approved_stage"):
        client.call("ecs", "run-task")


def test_runtime_sanitizes_error_and_pins_child_environment(monkeypatch):
    monkeypatch.delenv("AWS_ENDPOINT_URL", raising=False)
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(
            returncode=1,
            stdout="",
            stderr="An error occurred (AccessDeniedException) secret-provider-prose",
        )

    monkeypatch.setattr(r.subprocess, "run", run)
    client = r.Aws("synthetic", "unused", {("sts", "get-caller-identity")})
    with pytest.raises(r.Stop) as error:
        client.identity()
    assert str(error.value) == "get_caller_identity_AccessDeniedException"
    command, options = calls[0]
    assert command[command.index("--region") + 1] == "us-east-1"
    assert options["env"]["AWS_IGNORE_CONFIGURED_ENDPOINT_URLS"] == "true"
    assert options["env"]["AWS_MAX_ATTEMPTS"] == "1"


def test_runtime_rejects_endpoint_override(monkeypatch):
    monkeypatch.setenv("AWS_ENDPOINT_URL_ECS", "https://synthetic.invalid")
    with pytest.raises(r.Stop, match="endpoint_override"):
        r.Aws("synthetic", "unused")


@pytest.mark.parametrize("verifier", ["operator", "OPERATOR", ""])
def test_attendance_requires_distinct_valid_labels(verifier):
    with pytest.raises(r.Stop, match="distinct_attended_labels_required"):
        r.approval("APPROVED-SYNTHETIC", "operator", verifier)


def definition():
    return {
        "taskDefinitionArn": a.packet.TASK,
        "status": "ACTIVE",
        "taskRoleArn": a.TASK_ROLE,
        "executionRoleArn": a.EXEC_ROLE,
        "networkMode": "awsvpc",
        "cpu": "512",
        "memory": "1024",
        "runtimePlatform": {"cpuArchitecture": "ARM64", "operatingSystemFamily": "LINUX"},
        "containerDefinitions": [
            {
                "name": "initialize",
                "image": a.IMAGE,
                "entryPoint": ["/app/.venv/bin/python"],
                "environment": [
                    {
                        "name": "MARATHON_DB_HOST",
                        "value": "marathonphotodev-database-v1."
                        "cuzqu6ogwmuq.us-east-1.rds.amazonaws.com",
                    },
                    {"name": "MARATHON_DB_SSLROOTCERT", "value": "/app/certs/global-bundle.pem"},
                    {"name": "MARATHON_BOOTSTRAP_SECRET_ARN", "value": "synthetic-arn"},
                ],
                "logConfiguration": {
                    "options": {"awslogs-group": "synthetic", "awslogs-stream-prefix": "ecs"}
                },
            }
        ],
    }


@pytest.mark.parametrize("field,value", [("taskRoleArn", "other"), ("cpu", "1024")])
def test_authority_rejects_initializer_binding(field, value):
    data = definition()
    data[field] = value
    client = SimpleNamespace(
        identity=lambda: "synthetic-actor", call=lambda *args: {"taskDefinition": data}
    )
    with pytest.raises(r.Stop, match="initializer_binding"):
        a.inspect(client)


@pytest.fixture
def packet_request(tmp_path, monkeypatch):
    receipt = tmp_path / "receipt.json"
    receipt.write_text("{}", encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "files_sha256": {},
                "restore_verified_receipt_sha256": r.sha(receipt),
                "expires_at": time.time() + 300,
            }
        ),
        encoding="utf-8",
    )
    calls = []

    class Client:
        def __init__(self, profile, executable, allowed):
            calls.append(("allowlist", allowed))

        def call(self, *args):
            calls.append(args)
            raise AssertionError("unexpected AWS transport")

    monkeypatch.setattr(a, "Aws", Client)
    monkeypatch.setattr(
        a,
        "inspect",
        lambda client: (
            "synthetic-actor",
            definition(),
            {"MARATHON_BOOTSTRAP_SECRET_ARN": "synthetic-arn"},
            {},
        ),
    )
    monkeypatch.setattr(a.packet, "build_payload", lambda *args, **kwargs: {})
    args = SimpleNamespace(
        manifest=manifest,
        manifest_sha256=r.sha(manifest),
        receipt=receipt,
        submit=False,
        inspect_submission=False,
        profile="synthetic",
        aws_exe="unused",
        attempt=tmp_path / "attempt",
        approval_reference="APPROVED-SYNTHETIC",
        operator_label="operator",
        verifier_label="verifier",
    )
    return args, calls


def test_authority_default_cannot_read_secret_or_submit(packet_request, capsys):
    args, calls = packet_request
    a.run(args)
    assert calls == [("allowlist", a.READS)]
    assert not args.attempt.exists()
    assert json.loads(capsys.readouterr().out)["task_submitted"] is False


def test_authority_previous_intent_blocks_before_transport(packet_request):
    args, calls = packet_request
    args.submit = True
    args.attempt.mkdir()
    with pytest.raises(r.Stop, match="previous_probe_attempt_inspect_without_retry"):
        a.run(args)
    assert calls == []


def test_authority_expired_submission_blocks_before_transport(packet_request):
    args, calls = packet_request
    data = r.read(args.manifest)
    data["expires_at"] = 0
    args.manifest.write_text(json.dumps(data), encoding="utf-8")
    args.manifest_sha256 = r.sha(args.manifest)
    args.submit = True
    with pytest.raises(r.Stop, match="approval_packet_expired"):
        a.run(args)
    assert calls == []


def test_authority_uncertain_secret_read_preserves_intent_without_submission(packet_request):
    args, calls = packet_request
    args.submit = True
    with pytest.raises(AssertionError, match="unexpected AWS transport"):
        a.run(args)
    assert (args.attempt / "intent.json").is_file()
    assert not (args.attempt / "submitted.json").exists()
    assert calls[-1][:2] == ("secretsmanager", "get-secret-value")
    assert not any(item[:2] == ("ecs", "run-task") for item in calls)


def test_authority_inspect_submission_never_reads_secret(packet_request, monkeypatch):
    args, calls = packet_request
    args.inspect_submission = True
    args.attempt.mkdir()
    r.write_new(args.attempt / "intent.json", {"manifest_sha256": args.manifest_sha256})
    r.write_new(args.attempt / "submitted.json", {"task_arn": "synthetic-task"})
    collected = []
    monkeypatch.setattr(a, "collect", lambda *values: collected.append(values[2]))
    a.run(args)
    assert calls == [("allowlist", a.READS)]
    assert collected == ["synthetic-task"]


@pytest.mark.parametrize("malformed", [False, True])
def test_authority_readback_accepts_false_capability_but_not_nonboolean(
    tmp_path, monkeypatch, malformed
):
    arn = "arn:aws:ecs:us-east-1:089296488629:task/marathon-photo-dev/" + "a" * 32
    flags = dict.fromkeys(
        (
            "authority_probe_verified select_only_session schema_0016 exact_function_owner_and_acl "
            "existing_definer_zero_memberships master_createrole"
        ).split(),
        True,
    )
    flags.update(
        dict.fromkeys(
            (
                "master_rds_superuser master_admin_function_owner master_set_function_owner "
                "master_inherits_function_owner master_member_function_owner "
                "master_function_grant_option schema_owner_function_grant_option master_createdb"
            ).split(),
            False,
        )
    )
    if malformed:
        flags["master_function_grant_option"] = "false"

    def call(service, operation, *args):
        if service == "ecs":
            return {
                "tasks": [
                    {
                        "lastStatus": "STOPPED",
                        "taskDefinitionArn": a.packet.TASK,
                        "containers": [{"exitCode": 0}],
                    }
                ]
            }
        assert service == "logs" and operation == "get-log-events"
        return {"events": [{"message": json.dumps(flags)}]}

    monkeypatch.setattr(a.time, "sleep", lambda seconds: None)
    client = SimpleNamespace(call=call)
    if malformed:
        with pytest.raises(r.Stop, match="probe_log_receipt_pending_inspect_without_retry"):
            a.collect(client, definition(), arn, tmp_path)
        assert not (tmp_path / "verified.json").exists()
    else:
        a.collect(client, definition(), arn, tmp_path)
        assert r.read(tmp_path / "verified.json")["checks"] == flags


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    config = json.dumps(
        {"architecture": "arm64", "os": "linux", "config": {"User": "api"}}
    ).encode()
    image_id = "sha256:" + hashlib.sha256(config).hexdigest()
    (tmp_path / "api.image-id.txt").write_text(image_id, encoding="ascii")
    with tarfile.open(tmp_path / "api.docker.tar", "w") as archive:
        for name, contents in (
            ("manifest.json", json.dumps([{"Config": "config.json"}]).encode()),
            ("config.json", config),
        ):
            item = tarfile.TarInfo(name)
            item.size = len(contents)
            archive.addfile(item, io.BytesIO(contents))
    (tmp_path / "worker").mkdir()
    monkeypatch.setattr(artifacts, "source_inventory", lambda: {"synthetic.py": "abc"})
    monkeypatch.setattr(artifacts, "git", lambda *args: "f" * 40)
    return tmp_path


def worker(bundle, names):
    archive = bundle / "worker/worker.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        for name in names:
            entry = zipfile.ZipInfo("safe")
            entry.filename = name
            handle.writestr(entry, "synthetic")
    (bundle / "worker/manifest.json").write_text(
        json.dumps({"zip_sha256": r.sha(archive), "architecture": "arm64", "python": "3.13"}),
        encoding="utf-8",
    )


def test_artifact_seal_verify_and_tamper_rejection(bundle):
    worker(bundle, ["index.py", "package/module.py"])
    args = SimpleNamespace(artifacts=bundle)
    artifacts.seal(args)
    args.manifest_sha256 = r.sha(bundle / "release-manifest.json")
    artifacts.verify(args)
    assert r.read(bundle / "release-manifest.json")["published_to_aws"] is False
    with (bundle / "worker/worker.zip").open("ab") as stream:
        stream.write(b"tamper")
    with pytest.raises(r.Stop, match="worker_archive_changed"):
        artifacts.verify(args)


@pytest.mark.parametrize(
    "name", ["../escape", "/absolute", "C:/drive", "folder\\escape", ".aws/config", ".env"]
)
def test_artifact_rejects_unsafe_worker_paths(bundle, name, monkeypatch):
    worker(bundle, ["index.py", name])
    if "\\" in name:
        # Windows ZipInfo normalizes these on read; exercise the raw POSIX-name guard too.
        monkeypatch.setattr(
            artifacts.zipfile,
            "ZipFile",
            lambda *args: nullcontext(SimpleNamespace(namelist=lambda: ["index.py", name])),
        )
    with pytest.raises(r.Stop, match="worker_archive_paths"):
        artifacts.seal(SimpleNamespace(artifacts=bundle))


def test_artifact_inventory_rejects_dirty_source(monkeypatch):
    monkeypatch.setattr(artifacts, "git", lambda *args: " M synthetic.py")
    with pytest.raises(r.Stop, match="clean_exact_source_required"):
        artifacts.source_inventory()
