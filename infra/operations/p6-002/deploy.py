"""P6-002 deploy pipeline: put a main commit's API image and website on the hosted development
stack, check health, and roll back by itself if the checks fail.

Runs only in the `deploy` job of .github/workflows/deploy.yml, as the GitHub deploy role
(OIDC, no stored keys), after a reviewer approved the job in the protected `hosted-dev`
environment. That approval is the production_aws decision for this deployment (owner
decision, nabilazahraa, 11 Dec 2026). The infrastructure is not changed: every stack must
still run its reviewed P5-007 release template, and the API update reuses the live
HostedRuntime template and changes one parameter, Phase4ApiImageDigest.

    python deploy.py plan --source-sha SHA [--allow-older]
    python deploy.py run  --source-sha SHA --api-artifacts DIR --web-artifacts DIR [--allow-older]

`plan` is read-only. `run` does, in order: the API (only when its build inputs changed since
the running image), health, the website, health. On any failure after a change it rolls the
changed parts back (website alias to the previous deployment, API to the previous image),
then fails. A commit that changes database migrations is refused: migrations stay an
attended step (docs/runbooks/operations.md).

Output is JSON with fixed labels, digests and deployment IDs only; never credentials,
settings, URLs with tokens or error messages.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
for tool in ("p6-001", "p5-007", "p5-008", "p5-010"):
    sys.path.insert(1, str(HERE.parent / tool))

import api_artifacts  # noqa: E402
import api_release as base  # noqa: E402  (P5-010: reviewed HostedRuntime image-update helpers)
import frontend_release  # noqa: E402  (P5-008: sealed website build)
from release_deploy import change_set_changes  # noqa: E402

ACCOUNT = base.ACCOUNT
REGION = "us-east-1"
ROLE_SESSION = re.compile(
    rf"arn:aws:sts::{ACCOUNT}:assumed-role/MarathonPhotoDev-GitHubDeploy/[A-Za-z0-9_+=,.@-]+"
)
APP = "marathon-photo-dev-web"
API_URL = "https://avz7w6ob2i.execute-api.us-east-1.amazonaws.com"
WEB_URL = "https://marathon-photo-dev-web.amplify.app"
HEALTH = (f"{API_URL}/health/live", f"{API_URL}/health/ready", f"{WEB_URL}/")
# What the API image is built from (docs/runbooks/p4-009-release.md) and the database schema.
API_INPUTS = (
    ":(top)apps/api/Dockerfile",
    ":(top)apps/api/Dockerfile.dockerignore",
    ":(top)apps/api/pyproject.toml",
    ":(top)apps/api/uv.lock",
    ":(top)apps/api/src",
    ":(top)certs",
    ":(top)alembic.ini",
    ":(top)db/migrations",
    ":(top)docs/database",
    ":(top)scripts/stage3",
    ":(top).dockerignore",
    ":(top)docs/exec-plans/p3-rds-bootstrap-guard-hashes.json",
)
MIGRATION_INPUTS = (":(top)db/migrations", ":(top)alembic.ini")
MAIN = "refs/remotes/origin/main"
SHA = re.compile(r"[0-9a-f]{40}")
# Tags the release tools give API images: <task>-api-<commit> and deploy-api-<commit>-<run>.
IMAGE_TAG = re.compile(r"(?:[a-z0-9]+-)*api-([0-9a-f]{7,40})(?:-[0-9]+-[0-9]+)?")
CHANGE_SET = re.compile(r"deploy-(api|rollback)-[0-9a-f]{8}")


def require(value: object, label: str) -> None:
    if not value:
        raise ValueError(label)


# --- git -------------------------------------------------------------------------------------


def git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)


def on_main(sha: str) -> bool:
    """The commit is on main's first-parent history (a merge or direct commit on main)."""
    if not SHA.fullmatch(sha):
        return False
    listed = git("rev-list", "--first-parent", MAIN)
    return listed.returncode == 0 and sha in listed.stdout.split()


def resolve(prefix: str) -> str | None:
    found = git("rev-parse", "--verify", "--quiet", f"{prefix}^{{commit}}")
    value = found.stdout.strip()
    return value if found.returncode == 0 and SHA.fullmatch(value) else None


def changed(old: str, new: str, paths: tuple[str, ...]) -> bool:
    result = git("diff", "--quiet", old, new, "--", *paths)
    require(result.returncode in {0, 1}, "git_diff_failed")
    return result.returncode == 1


def is_ancestor(old: str, new: str) -> bool:
    return git("merge-base", "--is-ancestor", old, new).returncode == 0


# --- AWS -------------------------------------------------------------------------------------


def aws() -> tuple[Any, Any]:
    import boto3
    from botocore.config import Config

    session = boto3.Session(region_name=REGION)
    config = Config(
        connect_timeout=5, read_timeout=30, retries={"max_attempts": 3, "mode": "standard"}
    )
    identity = session.client("sts", config=config).get_caller_identity()
    require(identity["Account"] == ACCOUNT, "account_binding")
    require(ROLE_SESSION.fullmatch(identity["Arn"]), "github_deploy_role_required")
    return session, config


def run_reference() -> str:
    run, attempt = os.environ.get("GITHUB_RUN_ID", ""), os.environ.get("GITHUB_RUN_ATTEMPT", "")
    require(re.fullmatch(r"[0-9]{1,20}", run) and re.fullmatch(r"[0-9]{1,4}", attempt), "run_id")
    return f"{run}-{attempt}"


def live_api_source(session: Any, config: Any, digest: str) -> str:
    """The main commit the running API image was built from, from its registry tags."""
    ecr = session.client("ecr", config=config)
    found = ecr.describe_images(
        registryId=ACCOUNT,
        repositoryName=base.base_manifest()["api"]["repository"],
        imageIds=[{"imageDigest": digest}],
    )["imageDetails"]
    require(len(found) == 1, "live_image_not_in_registry")
    sources = set()
    for value in found[0].get("imageTags", []):
        match = IMAGE_TAG.fullmatch(value)
        commit = resolve(match.group(1)) if match else None
        if commit and on_main(commit):
            sources.add(commit)
    require(len(sources) == 1, "live_api_source_unknown")
    return sources.pop()


def plan(session: Any, config: Any, source_sha: str, allow_older: bool) -> dict[str, Any]:
    """Read-only: what this commit would change, and whether it may be deployed here."""
    require(on_main(source_sha), "source_not_on_main")
    current = base.preflight(session, config)["currentImageDigest"]
    live = live_api_source(session, config, current)
    require(allow_older or is_ancestor(live, source_sha), "older_than_live_use_allow_older")
    # The image's migration head must equal the database's; migrations are attended.
    require(not changed(live, source_sha, MIGRATION_INPUTS), "migration_pending_attended_step")
    return {
        "liveApiSource": live,
        "liveImageDigest": current,
        "apiChanged": changed(live, source_sha, API_INPUTS),
    }


# --- API ---------------------------------------------------------------------------------------


def image_tag(source_sha: str) -> str:
    return f"deploy-api-{source_sha}-{run_reference()}"


def update_image(
    session: Any, config: Any, kind: str, source: str, target: str, reference: str
) -> dict[str, Any]:
    """One HostedRuntime change set that moves the API from `source` to `target` image.

    The same checks as the reviewed P5-010 tool: base infrastructure on its release templates,
    the API steady on `source`, the live template reused, every other parameter unchanged and
    exactly the ApiTask/ApiService changes."""
    require(kind in {"api", "rollback"}, "change_kind")
    cf = session.client("cloudformation", config=config)
    base.require_base_infrastructure(cf)
    previous = base.parameter_values(cf)
    require(previous.get("Phase4ActivateApi") == "true", "api_not_active")
    require(previous.get(base.IMAGE_PARAMETER) == source, "api_not_on_source")
    base.require_api_on(base.api_service(session, config), source)
    require(base.image_in_registry(session, config, target), "target_image_not_in_registry")
    definitions = base.release_parameters()
    require(set(previous) == set(definitions), "live_parameters")
    binding = base.base_manifest()["stacks"][base.STACK]
    name = f"deploy-{kind}-{secrets.token_hex(4)}"
    request: dict[str, Any] = {
        "StackName": binding["id"],
        "ChangeSetName": name,
        "ChangeSetType": "UPDATE",
        "UsePreviousTemplate": True,
        "Parameters": [
            {"ParameterKey": key, "ParameterValue": target}
            if key == base.IMAGE_PARAMETER
            else {"ParameterKey": key, "UsePreviousValue": True}
            for key in definitions
        ],
        "Capabilities": ["CAPABILITY_NAMED_IAM"],
        "Description": reference,
        "RoleARN": binding["roleArn"],
    }
    created = cf.create_change_set(**request)
    deadline = time.monotonic() + 180
    while True:
        change, changes, _ = change_set_changes(cf, binding["id"], created["Id"])
        if change["Status"] not in {"CREATE_PENDING", "CREATE_IN_PROGRESS"}:
            break
        require(time.monotonic() < deadline, "change_set_deadline")
        time.sleep(3)
    require(change["Status"] == "CREATE_COMPLETE", "change_set_failed")
    require(change["ExecutionStatus"] == "AVAILABLE", "change_set_not_executable")
    verdict = base.classify(changes)
    require(not verdict["unexpected"] and not verdict["missing"], "change_set_not_as_expected")
    require(
        base.live_digest(cf, binding["id"], name) == binding["releaseSha256"], "change_set_template"
    )
    require(
        {p["ParameterKey"] for p in change.get("Parameters", [])} == set(definitions),
        "change_set_parameters",
    )
    for parameter in change["Parameters"]:
        key, value = parameter["ParameterKey"], parameter.get("ParameterValue")
        if key == base.IMAGE_PARAMETER:
            require(value == target, "change_set_image")
        elif not definitions[key].get("NoEcho"):
            require(value == previous.get(key), "change_set_parameter_value")
    cf.execute_change_set(StackName=binding["id"], ChangeSetName=name)
    return wait_for_api(session, config, target, name)


def wait_for_api(session: Any, config: Any, target: str, name: str) -> dict[str, Any]:
    binding = base.base_manifest()["stacks"][base.STACK]
    cf = session.client("cloudformation", config=config)
    deadline = time.monotonic() + 1500
    while True:
        status = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]["StackStatus"]
        if not status.endswith("_IN_PROGRESS"):
            break
        require(time.monotonic() < deadline, "stack_update_deadline")
        time.sleep(10)
    require(status == "UPDATE_COMPLETE", "stack_update_failed")
    require(base.live_digest(cf, binding["id"]) == binding["releaseSha256"], "template_readback")
    parameters = base.parameter_values(cf)
    require(parameters.get("Phase4ActivateApi") == "true", "activation_readback")
    require(parameters.get(base.IMAGE_PARAMETER) == target, "image_readback")
    service = base.api_service(session, config)
    base.require_api_on(service, target)
    return {"changeSet": name, "imageDigest": target, "apiService": base.shown(service)}


def publish_image(session: Any, config: Any, artifacts: Path, source_sha: str) -> str:
    sealed = api_artifacts.verify(artifacts, source_sha)
    image = sealed["imageManifestDigest"]
    require(base.DIGEST.fullmatch(image), "sealed_image_digest")
    if not base.image_in_registry(session, config, image):
        base.upload_image(session, config, artifacts, image, image_tag(source_sha))
    require(base.image_in_registry(session, config, image), "image_readback")
    return str(image)


def current_image(session: Any, config: Any) -> str:
    cf = session.client("cloudformation", config=config)
    return str(base.parameter_values(cf).get(base.IMAGE_PARAMETER))


# --- website -----------------------------------------------------------------------------------


def gen3(session: Any, action: str, payload: dict[str, Any]) -> dict[str, Any]:
    from phase4_publish import gen3 as call

    result: dict[str, Any] = call(session, action, payload)
    return result


def web_routes(session: Any) -> list[dict[str, Any]]:
    result = gen3(session, "list-aliases", {"AppName": APP, "EnvironmentName": "production"})
    require(not result.get("NextToken"), "web_routing_incomplete")
    routes = [a["RoutingConfig"] for a in result["Aliases"] if a.get("Type") == "ENVIRONMENT"]
    require(len(routes) == 1, "web_alias_binding")
    return list(routes[0])


def live_web_deployment(session: Any) -> str:
    routes = web_routes(session)
    require(len(routes) == 1 and routes[0].get("Weight") == 100, "web_not_on_one_deployment")
    value = routes[0]["DeploymentId"]
    require(isinstance(value, str) and re.fullmatch(r"[a-z0-9]{10}", value), "web_deployment_id")
    return str(value)


def wait_web(session: Any, identifier: str, deadline_seconds: int = 900) -> None:
    deadline = time.monotonic() + deadline_seconds
    while True:
        value = gen3(
            session,
            "get-deployment",
            {"AppName": APP, "EnvironmentName": "production", "DeploymentId": identifier},
        )
        require(value["Status"] in {"QUEUED", "IN_PROGRESS", "SUCCEEDED"}, "web_deployment_failed")
        if value["Status"] == "SUCCEEDED":
            require(
                value["SourceConfig"]["ManualUploadSource"]["SourceType"] == "PREBUILT_ARTIFACT",
                "web_source_type",
            )
            if web_routes(session) == [{"DeploymentId": identifier, "Weight": 100}]:
                return
        require(time.monotonic() < deadline, "web_deployment_deadline")
        time.sleep(5)


def publish_web(session: Any, artifacts: Path, source_sha: str) -> str:
    from phase4_publish import publish_frontend

    sealed = frontend_release.verify(artifacts, source_sha)
    result = publish_frontend(
        session,
        artifacts / frontend_release.ARCHIVE,
        sealed["archiveSha256"],
        sealed["deploymentZipSha256"],
    )
    identifier = str(result["deploymentId"])
    wait_web(session, identifier)
    return identifier


def route_web(session: Any, identifier: str) -> None:
    gen3(
        session,
        "update-alias-routing",
        {
            "AppName": APP,
            "EnvironmentName": "production",
            "AliasName": "production",
            "RoutingConfig": [{"DeploymentId": identifier, "Weight": 100}],
            "GradualRolloutConfig": {"PresetConfig": {"Preset": "ALL_AT_ONCE"}},
        },
    )
    deadline = time.monotonic() + 180
    while web_routes(session) != [{"DeploymentId": identifier, "Weight": 100}]:
        require(time.monotonic() < deadline, "web_rollback_readback")
        time.sleep(3)


# --- health ------------------------------------------------------------------------------------


def status(url: str) -> int:
    request = urllib.request.Request(url, headers={"User-Agent": "marathon-photo-deploy"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310 (fixed URLs)
            return int(response.status)
    except urllib.error.HTTPError as error:
        return int(error.code)
    except (urllib.error.URLError, TimeoutError, OSError):
        return 0


def healthy(attempts: int = 6, pause: float = 15) -> bool:
    """All three endpoints answer 200; a cold start may need a retry."""
    for attempt in range(attempts):
        if all(status(url) == 200 for url in HEALTH):
            return True
        if attempt + 1 < attempts:
            time.sleep(pause)
    return False


# --- run ---------------------------------------------------------------------------------------


def run(
    session: Any,
    config: Any,
    source_sha: str,
    api_artifacts_dir: Path,
    web_artifacts_dir: Path,
    allow_older: bool,
) -> dict[str, Any]:
    reference = f"DEPLOY-RUN-{run_reference()}"
    planned = plan(session, config, source_sha, allow_older)
    result: dict[str, Any] = {"sourceSha": source_sha, "plan": planned}
    previous_image = planned["liveImageDigest"]
    previous_web = live_web_deployment(session)
    result["previousWebDeployment"] = previous_web
    api_moved = web_moved = False
    try:
        if planned["apiChanged"]:
            image = publish_image(session, config, api_artifacts_dir, source_sha)
            if image != previous_image:
                api_moved = True
                result["api"] = update_image(
                    session, config, "api", previous_image, image, reference
                )
        require(healthy(), "health_failed_after_api")
        web_moved = True
        result["webDeployment"] = publish_web(session, web_artifacts_dir, source_sha)
        require(healthy(), "health_failed_after_web")
    except BaseException as error:
        result["failed"] = label(error)
        result["rolledBack"] = roll_back(
            session, config, previous_image, previous_web, api_moved, web_moved, reference
        )
        print(json.dumps(result, indent=1, sort_keys=True))
        raise SystemExit(1) from None
    result["completed"] = True
    return result


def roll_back(
    session: Any,
    config: Any,
    previous_image: str,
    previous_web: str,
    api_moved: bool,
    web_moved: bool,
    reference: str,
) -> dict[str, Any]:
    """Undo what moved, website first (it is newest), then the API. Each part is tried even
    if the other fails; the report says which ones are back."""
    report: dict[str, Any] = {}
    if web_moved:
        try:
            if live_web_deployment(session) != previous_web:
                route_web(session, previous_web)
            report["web"] = "restored"
        except BaseException as error:
            report["web"] = "failed:" + label(error)
    if api_moved:
        try:
            now = current_image(session, config)
            if now != previous_image:
                # A failed stack update rolls itself back; only a completed one is undone.
                update_image(session, config, "rollback", now, previous_image, reference)
            report["api"] = "restored"
        except BaseException as error:
            report["api"] = "failed:" + label(error)
    report["healthy"] = healthy(attempts=4)
    return report


def label(error: BaseException) -> str:
    report = getattr(error, "report", None)
    if callable(report):
        values = report()
        operation = values.get("operation") if isinstance(values, dict) else None
        if isinstance(operation, str) and re.fullmatch(r"[a-z0-9_.-]{1,80}", operation):
            return "operation_failed:" + operation
    text = str(error)
    if isinstance(error, ValueError) and re.fullmatch(r"[a-z0-9_]+", text):
        return text
    response = getattr(error, "response", None)
    code = response.get("Error", {}).get("Code") if isinstance(response, dict) else None
    if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9]{1,80}", code):
        return "aws:" + code
    return type(error).__name__


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    planning = sub.add_parser("plan")
    running = sub.add_parser("run")
    for command in (planning, running):
        command.add_argument("--source-sha", required=True)
        command.add_argument("--allow-older", action="store_true")
    running.add_argument("--api-artifacts", type=Path, required=True)
    running.add_argument("--web-artifacts", type=Path, required=True)
    args = parser.parse_args()
    require(SHA.fullmatch(args.source_sha), "source_sha")
    session, config = aws()
    if args.action == "plan":
        result = plan(session, config, args.source_sha, args.allow_older)
    else:
        result = run(
            session,
            config,
            args.source_sha,
            args.api_artifacts,
            args.web_artifacts,
            args.allow_older,
        )
    print(json.dumps(result, indent=1, sort_keys=True))


def safe_main() -> None:
    """Print only fixed labels; never tracebacks, messages or request values."""
    try:
        main()
    except SystemExit:
        raise
    except BaseException as error:
        print(json.dumps({"completed": False, "label": label(error)}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    safe_main()
