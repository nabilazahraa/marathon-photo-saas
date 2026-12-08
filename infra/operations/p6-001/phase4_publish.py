"""Publish the already sealed OCI/prebuilt artifacts after manifest approval only."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

from phase4_contract import ACCOUNT, IMAGE, REGION, REPOSITORY, canonical, require, sha
from phase4_diagnostics import check_cli, diagnosed, operation, receipt
from seal_phase4_artifacts import file_sha256, seal_api


@diagnosed("artifact.publish")
def publish_api(client, artifact_directory, expected):
    """Upload original blob and manifest bytes; no login token or tag overwrite."""
    sealed = seal_api(
        artifact_directory / "api.oci.tar", artifact_directory / "application-source.tar"
    )
    require(sealed == expected, "api_artifact_binding")
    repository = client.describe_repositories(registryId=ACCOUNT, repositoryNames=[REPOSITORY])[
        "repositories"
    ][0]
    require(
        repository["repositoryArn"] == f"arn:aws:ecr:{REGION}:{ACCOUNT}:repository/{REPOSITORY}"
        and repository["imageTagMutability"] == "IMMUTABLE",
        "repository_binding",
    )
    tag = "p6-phase4-ba196f6"
    found = client.batch_get_image(
        registryId=ACCOUNT,
        repositoryName=REPOSITORY,
        imageIds=[{"imageTag": tag}],
        acceptedMediaTypes=["application/vnd.oci.image.manifest.v1+json"],
    )
    require(
        not any(f["failureCode"] != "ImageNotFound" for f in found.get("failures", [])),
        "registry_read_failed",
    )
    if found["images"]:
        require(
            len(found["images"]) == 1 and found["images"][0]["imageId"]["imageDigest"] == IMAGE,
            "existing_tag_conflict",
        )
        require(
            sha(found["images"][0]["imageManifest"].encode()) == IMAGE[7:],
            "existing_manifest_binding",
        )
        return {"apiPublished": True, "existingIdenticalImageReused": True}
    with tarfile.open(artifact_directory / "api.oci.tar") as handle:
        index = json.load(handle.extractfile("index.json"))
        manifest_bytes = handle.extractfile(
            "blobs/sha256/" + index["manifests"][0]["digest"][7:]
        ).read()
        manifest = json.loads(manifest_bytes)
        descriptors = [manifest["config"], *manifest["layers"]]
        available = client.batch_check_layer_availability(
            registryId=ACCOUNT,
            repositoryName=REPOSITORY,
            layerDigests=[d["digest"] for d in descriptors],
        )
        require(
            all(f["failureCode"] == "MissingLayerDigest" for f in available.get("failures", [])),
            "registry_layer_check_failed",
        )
        present = verified_available(available, descriptors)
        for descriptor in descriptors:
            if descriptor["digest"] in present:
                continue
            upload = client.initiate_layer_upload(registryId=ACCOUNT, repositoryName=REPOSITORY)
            size = upload["partSize"]
            require(5 * 1024**2 <= size <= 20 * 1024**2, "registry_part_size")
            stream = handle.extractfile("blobs/sha256/" + descriptor["digest"][7:])
            offset = 0
            digest = hashlib.sha256()
            while part := stream.read(size):
                acknowledged = client.upload_layer_part(
                    registryId=ACCOUNT,
                    repositoryName=REPOSITORY,
                    uploadId=upload["uploadId"],
                    partFirstByte=offset,
                    partLastByte=offset + len(part) - 1,
                    layerPartBlob=part,
                )
                require(
                    acknowledged.get("uploadId") == upload["uploadId"]
                    and acknowledged.get("lastByteReceived") == offset + len(part) - 1,
                    "registry_upload_acknowledgement",
                )
                digest.update(part)
                offset += len(part)
            require(offset == descriptor["size"], "registry_blob_size")
            require(
                "sha256:" + digest.hexdigest() == descriptor["digest"], "registry_local_blob_digest"
            )
            complete = client.complete_layer_upload(
                registryId=ACCOUNT,
                repositoryName=REPOSITORY,
                uploadId=upload["uploadId"],
                layerDigests=[descriptor["digest"]],
            )
            require(complete["layerDigest"] == descriptor["digest"], "registry_blob_digest")
        result = client.put_image(
            registryId=ACCOUNT,
            repositoryName=REPOSITORY,
            imageTag=tag,
            imageDigest=IMAGE,
            imageManifest=manifest_bytes.decode(),
            imageManifestMediaType=manifest["mediaType"],
        )
        require(result["image"]["imageId"]["imageDigest"] == IMAGE, "registry_manifest_digest")
        check = client.batch_get_image(
            registryId=ACCOUNT,
            repositoryName=REPOSITORY,
            imageIds=[{"imageDigest": IMAGE}],
            acceptedMediaTypes=[manifest["mediaType"]],
        )
        require(
            len(check["images"]) == 1
            and check["images"][0]["imageManifest"].encode() == manifest_bytes,
            "registry_readback",
        )
    return {"apiPublished": True, "manifestBytesPreserved": True}


def verified_available(available, descriptors):
    expected = {d["digest"]: d["size"] for d in descriptors}
    require(len(expected) == len(descriptors), "registry_duplicate_descriptors")
    rows = available.get("layers")
    failures = available.get("failures")
    require(isinstance(rows, list) and isinstance(failures, list), "registry_incomplete_inventory")
    seen, present = set(), set()
    for row in rows:
        digest = row["layerDigest"]
        require(
            digest in expected
            and digest not in seen
            and row["layerAvailability"] in {"AVAILABLE", "UNAVAILABLE"},
            "registry_unexpected_inventory",
        )
        seen.add(digest)
        if row["layerAvailability"] == "AVAILABLE":
            require(
                type(row.get("layerSize")) is int and row["layerSize"] == expected[digest],
                "registry_available_blob_size",
            )
            present.add(digest)
    for row in failures:
        digest = row["layerDigest"]
        require(
            digest in expected
            and digest not in seen
            and row["failureCode"] == "MissingLayerDigest",
            "registry_unexpected_inventory",
        )
        seen.add(digest)
    require(seen == set(expected), "registry_incomplete_inventory")
    return present


def frontend_zip(archive: Path, expected_hash):
    """Deterministic ZIP of existing .amplify contents; never rebuild or inject env."""
    require(file_sha256(archive) == expected_hash, "frontend_archive_binding")
    result = io.BytesIO()
    with (
        tarfile.open(archive) as source,
        zipfile.ZipFile(result, "w", compression=zipfile.ZIP_STORED) as target,
    ):
        members = source.getmembers()
        require(len({m.name for m in members}) == len(members), "frontend_duplicate_members")
        for member in sorted(members, key=lambda m: m.name):
            path = PurePosixPath(member.name)
            require(
                not path.is_absolute()
                and ".." not in path.parts
                and "\\" not in member.name
                and path.parts[0] == ".amplify"
                and (member.isdir() or member.isfile()),
                "frontend_archive_path",
            )
            if member.isdir():
                continue
            info = zipfile.ZipInfo(
                PurePosixPath(*path.parts[1:]).as_posix(), date_time=(2026, 12, 7, 0, 0, 0)
            )
            info.create_system = 3
            info.external_attr = (0o100000 | (member.mode & 0o777)) << 16
            info.compress_type = zipfile.ZIP_STORED
            target.writestr(info, source.extractfile(member).read())
        require("deployment-manifest.json" in target.namelist(), "frontend_deployment_manifest")
    return result.getvalue()


def gen3(session, action, payload):
    with operation("amplify." + action):
        return _gen3(session, action, payload)


def _gen3(session, action, payload):
    """Use the installed CLI service model; this locked Python SDK predates Gen3."""
    require(
        action
        in {
            "get-app",
            "get-deployment",
            "get-environment",
            "list-aliases",
            "list-deployments-for-environment",
            "update-alias-routing",
        },
        "gen3_action",
    )
    credentials = session.get_credentials().get_frozen_credentials()
    environment = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_", "MARATHON_"))}
    environment.update(
        AWS_ACCESS_KEY_ID=credentials.access_key,
        AWS_SECRET_ACCESS_KEY=credentials.secret_key,
        AWS_SESSION_TOKEN=credentials.token,
        AWS_DEFAULT_REGION=REGION,
        AWS_EC2_METADATA_DISABLED="true",
        AWS_MAX_ATTEMPTS="1",
        AWS_CLI_AUTO_PROMPT="off",
        AWS_PAGER="",
    )
    # These finite actions take only public resource IDs and content hashes.
    # No settings/proxy values, upload URLs or credentials enter argv/files.
    process = subprocess.run(
        [
            "aws",
            "amplifygen3-api",
            action,
            "--cli-input-json",
            canonical(payload).decode(),
            "--output",
            "json",
        ],
        capture_output=True,
        env=environment,
        timeout=60,
    )
    check_cli(process, "amplify." + action)
    return json.loads(process.stdout)


@diagnosed("amplify.publish")
def publish_frontend(session, archive, expected_hash, expected_zip_hash):
    body = frontend_zip(archive, expected_hash)
    require(sha(body) == expected_zip_hash, "frontend_zip_binding")
    app = "marathon-photo-dev-web"
    current = gen3(session, "get-app", {"AppName": app})
    require(
        current["AppArn"] == f"arn:aws:amplifygen3:{REGION}:{ACCOUNT}:app/{app}"
        and not current.get("Backend")
        and not current.get("SourceConfig"),
        "existing_frontend_only_app",
    )
    environment = gen3(
        session, "get-environment", {"AppName": app, "EnvironmentName": "production"}
    )
    require(
        environment["EnvironmentName"] == "production"
        and environment["GradualRolloutConfig"] == {"PresetConfig": {"Preset": "ALL_AT_ONCE"}},
        "gen3_environment_binding",
    )
    zip_path = archive.with_name("frontend-deploy.zip")
    if zip_path.exists():
        require(file_sha256(zip_path) == expected_zip_hash, "existing_frontend_zip")
    else:
        zip_path.write_bytes(body)
    credentials = session.get_credentials().get_frozen_credentials()
    process_env = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_", "MARATHON_"))}
    process_env.update(
        AWS_ACCESS_KEY_ID=credentials.access_key,
        AWS_SECRET_ACCESS_KEY=credentials.secret_key,
        AWS_SESSION_TOKEN=credentials.token,
        AWS_DEFAULT_REGION=REGION,
        AWS_EC2_METADATA_DISABLED="true",
        AWS_MAX_ATTEMPTS="1",
        AWS_CLI_AUTO_PROMPT="off",
        AWS_PAGER="",
        AWS_CLI_COLOR="off",
    )
    # AWS documents that a --prebuilt ZIP is uploaded unchanged, with no build.
    # Explicit existing app/env plus IAM restrictions prohibit app/backend creation.
    p = subprocess.run(
        [
            "aws",
            "amplifygen3",
            "deploy",
            "--app",
            app,
            "--env",
            "production",
            "--prebuilt",
            str(zip_path.resolve()),
            "--no-wait",
            "--region",
            REGION,
        ],
        capture_output=True,
        env=process_env,
        timeout=180,
        cwd=zip_path.parent,
    )
    check_cli(p, "amplify.publish")
    require(
        file_sha256(zip_path) == expected_zip_hash,
        "gen3_prebuilt_publication_failed",
    )
    text = re.sub(r"\x1b\[[0-9;]*m", "", p.stdout.decode(errors="replace"))
    found = re.search(r"DeploymentID\s+(?:d-)?([a-z0-9]{10})\s+created", text)
    require(found, "gen3_deployment_id_readback")
    receipt({"frontendDeploymentId": found.group(1)})
    return {"frontendDeploymentCreated": True, "deploymentId": found.group(1)}
