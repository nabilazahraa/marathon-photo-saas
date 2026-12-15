"""P6-002 deploy pipeline: put a main commit's API image, worker package and website on the
hosted development stack, check health, and roll back by itself if the checks fail.

Runs only in the `deploy` job of .github/workflows/deploy.yml, as the GitHub deploy role
(OIDC, no stored keys), after a reviewer approved the job in the protected `hosted-dev`
environment. That approval is the production_aws decision for this deployment (owner
decision, nabilazahraa, 11 Dec 2026). The infrastructure is not changed: every stack must
still run its reviewed release template (now branding cleanup,
infra/operations/branding-cleanup/release), and
the API update reuses the live HostedRuntime template and changes one parameter,
Phase4ApiImageDigest.

    python deploy.py plan --source-sha SHA [--allow-older]
    python deploy.py run  --source-sha SHA --api-artifacts DIR --web-artifacts DIR
                          --worker-artifacts DIR [--allow-older] [--migration-checked]

`plan` is read-only. `run` does, in order: the API (only when its build inputs changed since
the running image), health, the worker (only when the sealed package differs from the one
the Processing stack runs), the website, health. On any failure after a change it rolls the
changed parts back (website alias to the previous deployment, worker to the previous
package, API to the previous image), then fails.

The worker (owner decision, nabilazahraa, 15 Dec 2026, after worker changes merged on 12 Dec
never reached the Lambda functions): both functions of MarathonPhotoDevProcessing run one
package (WorkerPackageKey). The pipeline uploads the sealed ZIP under its SHA-256 name and
moves only that parameter with the live template reused, through the narrow
MarathonPhotoDev-WorkerDeployExecution role. It never changes the Processing template: if
the stack does not run the reviewed release template named in worker.json, a worker change
is refused before anything moves (processing_release_pending_use_attended_release).

A commit that adds database migrations (P6-002 part 2) deploys the API in two steps around
them: the new image is registered while the service keeps the old one, the
MarathonPhotoDev-MigrationStarter state machine runs the new image's private migration task
(scripts/stage3/pipeline_migration_task.py; CI never sees the database password), and only
then the service moves. Only added migrations with a reviewed spec are accepted; the database
is never rolled back (docs/runbooks/operations.md section 3).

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
import worker_artifacts  # noqa: E402  (P6-002: sealed worker package)
from release_deploy import change_set_changes  # noqa: E402

# The latest release templates: branding cleanup (infra/operations/branding-cleanup/
# cleanup_templates.py), the P6-010 templates with the API role allowed to delete replaced
# event logos and covers (SecurityFoundation RuntimeBoundary and Application DemoApi policy;
# the operator applies both with cleanup_deploy.py). P6-010 (p6-010/domain_templates.py) is the
# P6-009 templates with the API's allowed origin set to https://fotosho.co; P6-009 is the
# P6-002 part 2 templates plus staff invitations. The reviewed P5-010 helpers read their
# manifest and HostedRuntime parameters from here. HostedRuntime is the P6-010 template in this
# release (base equals release), so a stack still on the P6-009 one is refused
# (base_template_hostedruntime); the switch and ride mechanics below stay for a release that
# changes it.
RELEASE = HERE.parent / "branding-cleanup" / "release"
base.BASE_MANIFEST_PATH = RELEASE / "release.json"
# Whether HostedRuntime's release template may ride with an API change while the stack still
# runs the previous one. False since P6-010, whose allowed origin had to move together with the
# Gen3 app's MARATHON_WEB_ORIGIN (only the operator applied it, p6-010/domain_deploy.py); an API
# change before that is refused (hosted_runtime_switch_pending). The branding cleanup release
# has no previous HostedRuntime template, so this has no effect until a release adds one.
RIDE_WITH_API = False


def runtime_template() -> bytes:
    """The committed release HostedRuntime template, checked against its manifest."""
    raw = (RELEASE / "HostedRuntime.release.template.json").read_bytes()
    require(
        base.sha(base.canonical(json.loads(raw)))
        == base.base_manifest()["stacks"][base.STACK]["releaseSha256"],
        "base_template_file",
    )
    return raw


def release_parameters() -> dict[str, Any]:
    """Parameter definitions of the HostedRuntime template every change set uses (P6-002)."""
    result: dict[str, Any] = json.loads(runtime_template())["Parameters"]
    return result


base.release_parameters = release_parameters

ACCOUNT = base.ACCOUNT
REGION = "us-east-1"
ROLE_SESSION = re.compile(
    rf"arn:aws:sts::{ACCOUNT}:assumed-role/MarathonPhotoDev-GitHubDeploy/[A-Za-z0-9_+=,.@-]+"
)
APP = "marathon-photo-dev-web"
# P6-012: the API's custom domain, the address the website calls (the execute-api address of
# the same stage also still answers).
API_URL = "https://api.fotosho.co"
WEB_URL = "https://fotosho.co"  # P6-010 public address (the Gen3 address also serves pages)
API_HEALTH = (f"{API_URL}/health/live", f"{API_URL}/health/ready")
HEALTH = (*API_HEALTH, f"{WEB_URL}/")
# A stack update can run for this long; the run starts a step only if the step and a full
# rollback still fit in the role session (the workflow exports its expiry).
STACK_WAIT = 1200
WEB_WAIT = 900
CHANGE_SET_WAIT = 180  # change set creation, website upload, alias readback: 180 s each
HEALTH_WAIT = 450  # six attempts of three 20 s requests with 15 s pauses, rounded up
MIGRATION_WAIT = 1260  # the starter's 1200 s task limit, then the result
API_MOVE = CHANGE_SET_WAIT + STACK_WAIT
# API step: change set, stack update, API health, then a rollback change set and update.
BEFORE_API = 2 * API_MOVE + HEALTH_WAIT + 300
# With migrations: dormant step, migration, activation, API health, then the rollback.
LOG_WAIT = 60  # the task's result line reaching CloudWatch Logs
FINAL_HEALTH = 300  # the rollback's closing health check (four attempts)
BEFORE_MIGRATION_API = 3 * API_MOVE + MIGRATION_WAIT + LOG_WAIT + HEALTH_WAIT + FINAL_HEALTH + 300
# Website step: upload, wait, health, then waiting out the deployment, alias rollback and
# the API rollback (change set and update).
BEFORE_WEB = 2 * WEB_WAIT + 3 * CHANGE_SET_WAIT + HEALTH_WAIT + API_MOVE
STABLE = {"CREATE_COMPLETE", "UPDATE_COMPLETE", "UPDATE_ROLLBACK_COMPLETE"}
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
IMAGE, ACTIVATE, PREVIOUS = base.IMAGE_PARAMETER, "Phase4ActivateApi", "Phase4PreviousApiTaskArn"
API_KEYS = (IMAGE, ACTIVATE, PREVIOUS)
# Added migration files: a module, its SQL and its reviewed spec (pipeline_migration.py).
MIGRATION_FILE = re.compile(
    r"db/migrations/(?:versions/([0-9]{4})_[a-z0-9_]+\.py"
    r"|([0-9]{4})_[a-z0-9_]+\.sql|specs/([0-9]{4})\.json)"
)
TASK_DEFINITION = re.compile(
    rf"arn:aws:ecs:{REGION}:{ACCOUNT}:task-definition/marathon-photo-dev-api:[0-9]+"
)
TASK = re.compile(rf"arn:aws:ecs:{REGION}:{ACCOUNT}:task/marathon-photo-dev/[0-9a-f]{{32}}")
STARTER = f"arn:aws:states:{REGION}:{ACCOUNT}:stateMachine:MarathonPhotoDev-MigrationStarter"
PROCESSING_QUEUE = f"https://sqs.{REGION}.amazonaws.com/{ACCOUNT}/marathon-photo-dev-processing"
LOG_GROUP = "MarathonPhotoDev-HostedRuntime-v1"
EVIDENCE_KEYS = (
    "setup_committed",
    "migration_committed",
    "cleanup_completed",
    "catalog_verified",
    "temporary_login_disabled",
    "authority_restored",
)
MAIN = "refs/remotes/origin/main"
SHA = re.compile(r"[0-9a-f]{40}")
# Tags the release tools give API images: <task>-api-<commit> and deploy-api-<commit>-<run>.
IMAGE_TAG = re.compile(r"(?:[a-z0-9]+-)*api-([0-9a-f]{7,40})(?:-[0-9]+-[0-9]+)?")
CHANGE_SET = re.compile(r"deploy-(api|rollback)-[0-9a-f]{8}")
# Worker (P6-002, 15 Dec 2026): the binding and the reviewed Processing template it pins.
WORKER = json.loads((HERE / "worker.json").read_bytes())
WORKER_KEY = WORKER["packageParameter"]
WORKER_CHANGE_SET = re.compile(r"deploy-worker-[0-9a-f]{8}")
# A Lambda code update is quick; the stack wait still bounds a stuck update.
WORKER_STACK_WAIT = 600
FUNCTION_WAIT = 120  # each function's LastUpdateStatus reaching Successful
WORKER_MOVE = CHANGE_SET_WAIT + WORKER_STACK_WAIT + FUNCTION_WAIT
# Worker step: the move, API health, then its rollback (after waiting out a still-running
# update and function updates), the API rollback and the closing health check.
BEFORE_WORKER = (
    WORKER_MOVE
    + HEALTH_WAIT
    + WORKER_STACK_WAIT
    + FUNCTION_WAIT
    + WORKER_MOVE
    + API_MOVE
    + FINAL_HEALTH
    + 300
)
# Any live key the plan may read: before the P6-002 worker release, keys had no prefix.
LIVE_KEY = re.compile(r"(?:p6-002-worker/)?[0-9a-f]{64}\.zip")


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


def seconds_left() -> float:
    """Seconds left on the role session (DEPLOY_CREDENTIALS_EXPIRE, set by the workflow)."""
    from datetime import datetime

    value = os.environ.get("DEPLOY_CREDENTIALS_EXPIRE", "")
    require(value, "credential_expiry_unknown")
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() - time.time()


def require_time(seconds: int, label: str) -> None:
    require(seconds_left() >= seconds, label)


def main_tip() -> str | None:
    return resolve(MAIN)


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
    # Without allow_older only the newest main commit deploys, so neither the API nor the
    # website can move backwards.
    require(allow_older or source_sha == main_tip(), "not_newest_main_use_allow_older")
    cf = session.client("cloudformation", config=config)
    runtime_current = require_infrastructure(cf)
    parameters = base.parameter_values(cf)
    require(parameters.get(ACTIVATE) == "true", "api_not_active")
    current = str(parameters.get(IMAGE))
    require(base.DIGEST.fullmatch(current), "current_image_parameter")
    live = live_api_source(session, config, current)
    older = not is_ancestor(live, source_sha)
    require(allow_older or not older, "older_than_live_use_allow_older")
    migrations = migration_plan(live, source_sha)
    # Migrations are forward-only: an older commit must not run on a newer schema it lacks.
    require(not (older and changed(live, source_sha, MIGRATION_INPUTS)), "older_schema_refused")
    return {
        "liveApiSource": live,
        "liveImageDigest": current,
        "apiChanged": changed(live, source_sha, API_INPUTS),
        "migrations": migrations,
        "liveWorkerPackageKey": worker_values(cf)[WORKER_KEY],
        "processingTemplate": "release" if processing_current(cf) else "release_pending",
        "hostedRuntimeTemplate": "release"
        if runtime_current
        else "previous_moves_with_next_api"
        if RIDE_WITH_API
        else "previous_apply_with_operator_tool",
    }


def migration_plan(live: str, source: str) -> list[str]:
    """The new revisions this commit adds after the running image's head, oldest first.

    Only added files (a migration module, its SQL and its reviewed spec); an existing
    migration or alembic.ini never changes. The specs and the graph are checked here, before
    anything moves, with the same code the private task runs (pipeline_migration.py)."""
    if not changed(live, source, MIGRATION_INPUTS) or not is_ancestor(live, source):
        return []
    listed = git("diff", "--name-status", "--no-renames", live, source, "--", *MIGRATION_INPUTS)
    require(listed.returncode == 0, "git_diff_failed")
    revisions, specs = set(), set()
    for line in listed.stdout.splitlines():
        status, _, path = line.partition("\t")
        require(status == "A", "existing_migration_changed")
        match = MIGRATION_FILE.fullmatch(path)
        require(match, "migration_path")
        if match.group(1):
            revisions.add(match.group(1))
        elif match.group(3):
            specs.add(match.group(3))
    require(revisions, "migration_module_required")
    require(specs == revisions, "migration_spec_missing")
    # The deploy tools check the specs in their own checkout: the newest main commit.
    require(source == resolve("HEAD"), "migrations_deploy_from_the_newest_main_only")
    pipeline = migration_module()
    script = pipeline.scripts(ROOT)
    heads = script.get_heads()
    require(len(heads) == 1, "single_migration_head_required")
    order, revision = [], heads[0]
    while revision in revisions:
        order.insert(0, revision)
        revision = script.get_revision(revision).down_revision
    require(set(order) == revisions and isinstance(revision, str), "migration_graph_binding")
    require(pipeline.pending(ROOT, revision) == order, "migration_graph_binding")
    require(git("cat-file", "-e", f"{live}:db/migrations/versions").returncode == 0, "live_tree")
    live_files = git("ls-tree", "--name-only", f"{live}:db/migrations/versions").stdout.split()
    require(any(f.startswith(revision + "_") for f in live_files), "live_head_binding")
    pipeline.combined(ROOT, order)
    return order


def migration_module() -> Any:
    sys.path.insert(1, str(ROOT / "scripts/stage3"))
    import pipeline_migration

    return pipeline_migration


# --- API ---------------------------------------------------------------------------------------


def require_infrastructure(cf: Any) -> bool:
    """Every stack runs its reviewed release template; True when HostedRuntime already runs
    the current release one, False when it still runs the previous one (nothing else is
    accepted). Unlike the P5-010 tool, a stack back on its template after a failed update
    (UPDATE_ROLLBACK_COMPLETE) is stable."""
    current = True
    for name, binding in base.base_manifest()["stacks"].items():
        found = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]
        require(found["StackStatus"] in STABLE, "stack_not_stable")
        digest = base.live_digest(cf, binding["id"])
        if name == base.STACK and digest != binding["releaseSha256"]:
            require(digest == binding["baseSha256"], "base_template_" + name.lower())
            current = False
        else:
            require(digest == binding["releaseSha256"], "base_template_" + name.lower())
    return current


def image_tag(source_sha: str) -> str:
    return f"deploy-api-{source_sha}-{run_reference()}"


def api_values(cf: Any) -> dict[str, str]:
    values = base.parameter_values(cf)
    return {key: str(values.get(key)) for key in API_KEYS}


def expected_changes(
    before: dict[str, str], after: dict[str, str]
) -> tuple[dict[str, set[tuple[str, str]]], set[str]]:
    """What a move from `before` to `after` may change: required and optional resources.

    The image parameter replaces ApiTask. The service moves when it ends up active on a
    different task definition; it stays put when the move only leaves the API dormant (the
    new task definition is registered, the service keeps running the previous one)."""
    task = ("Modify", "True")
    service = {("Modify", "False")}
    allowed: dict[str, set[tuple[str, str]]] = {}
    optional: set[str] = set()
    if before[IMAGE] != after[IMAGE]:
        allowed["ApiTask"] = {task}
    if after[ACTIVATE] == "true":
        allowed["ApiService"] = service
    else:
        allowed["ApiService"] = service | {("Modify", "Conditional")}
        optional.add("ApiService")
    return allowed, optional


def update_api(
    session: Any,
    config: Any,
    kind: str,
    before: dict[str, str],
    after: dict[str, str],
    reference: str,
    state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One HostedRuntime change set that moves the API parameters from `before` to `after`.

    The same checks as the reviewed P5-010 tool: base infrastructure on its release templates,
    the live template reused (or, while HostedRuntime still runs the previous template, the
    committed release template sent instead; the two have the same parameters),
    every other parameter unchanged and exactly the expected
    ApiTask/ApiService changes. Moves: a new image (active to active); a dormant step (new
    image registered, the service stays on its task definition, for a migration); activation
    (the service moves to the registered task definition); a rollback (back to `before` of
    the deployment). A rollback does not need the API steady: a crashing image must still be
    replaced. `state["apiExecuted"]` is set just before the change set runs; a refused change
    set is deleted and moves nothing."""
    require(kind in {"api", "rollback"}, "change_kind")
    require(set(before) == set(after) == set(API_KEYS), "api_parameters")
    cf = session.client("cloudformation", config=config)
    runtime_current = require_infrastructure(cf)
    require(runtime_current or RIDE_WITH_API, "hosted_runtime_switch_pending")
    previous = base.parameter_values(cf)
    require(api_values(cf) == before, "api_not_on_source")
    service = base.api_service(session, config)
    if kind == "api":
        require_steady(service, before)
    require(base.image_in_registry(session, config, after[IMAGE]), "target_image_not_in_registry")
    if after[ACTIVATE] != "true":
        # Dormant: the service must keep exactly the task definition it runs now.
        require(after[PREVIOUS] == service["taskDefinition"], "dormant_previous_task")
    definitions = base.release_parameters()
    require(set(previous) == set(definitions), "live_parameters")
    binding = base.base_manifest()["stacks"][base.STACK]
    name = f"deploy-{kind}-{secrets.token_hex(4)}"
    request: dict[str, Any] = {
        "StackName": binding["id"],
        "ChangeSetName": name,
        "ChangeSetType": "UPDATE",
        **(
            {"UsePreviousTemplate": True}
            if runtime_current
            else {"TemplateBody": runtime_template().decode()}
        ),
        "Parameters": [
            {"ParameterKey": key, "ParameterValue": after[key]}
            if key in API_KEYS and after[key] != before[key]
            else {"ParameterKey": key, "UsePreviousValue": True}
            for key in definitions
        ],
        "Capabilities": ["CAPABILITY_NAMED_IAM"],
        "Description": reference,
        "RoleARN": binding["roleArn"],
    }
    created = cf.create_change_set(**request)
    try:
        check_change_set(cf, binding, created["Id"], name, definitions, previous, before, after)
    except BaseException:
        try:
            cf.delete_change_set(StackName=binding["id"], ChangeSetName=name)
        except Exception:  # noqa: BLE001  (best effort; the refusal is what matters)
            pass
        raise
    if state is not None:
        state["apiExecuted"] = True
    cf.execute_change_set(StackName=binding["id"], ChangeSetName=name)
    result = wait_for_api(session, config, after, service["taskDefinition"], name)
    result["template"] = "reused" if runtime_current else "release_applied"
    return result


def check_change_set(
    cf: Any,
    binding: dict[str, Any],
    change_id: str,
    name: str,
    definitions: dict[str, Any],
    previous: dict[str, Any],
    before: dict[str, str],
    after: dict[str, str],
) -> None:
    deadline = time.monotonic() + 180
    while True:
        change, changes, _ = change_set_changes(cf, binding["id"], change_id)
        if change["Status"] not in {"CREATE_PENDING", "CREATE_IN_PROGRESS"}:
            break
        require(time.monotonic() < deadline, "change_set_deadline")
        time.sleep(3)
    require(change["Status"] == "CREATE_COMPLETE", "change_set_failed")
    require(change["ExecutionStatus"] == "AVAILABLE", "change_set_not_executable")
    allowed, optional = expected_changes(before, after)
    require(
        all(changes[k] in allowed.get(k, set()) for k in changes)
        and set(allowed) - optional <= set(changes),
        "change_set_not_as_expected",
    )
    require(
        base.live_digest(cf, binding["id"], name) == binding["releaseSha256"], "change_set_template"
    )
    require(
        {p["ParameterKey"] for p in change.get("Parameters", [])} == set(definitions),
        "change_set_parameters",
    )
    for parameter in change["Parameters"]:
        key, value = parameter["ParameterKey"], parameter.get("ParameterValue")
        if key in API_KEYS:
            require(value == after[key], "change_set_api_parameter")
        elif not definitions[key].get("NoEcho"):
            require(value == previous.get(key), "change_set_parameter_value")


def wait_for_api(
    session: Any, config: Any, after: dict[str, str], service_before: str, name: str
) -> dict[str, Any]:
    binding = base.base_manifest()["stacks"][base.STACK]
    cf = session.client("cloudformation", config=config)
    deadline = time.monotonic() + STACK_WAIT
    while True:
        status = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]["StackStatus"]
        if not status.endswith("_IN_PROGRESS"):
            break
        require(time.monotonic() < deadline, "stack_update_deadline")
        time.sleep(10)
    require(status == "UPDATE_COMPLETE", "stack_update_failed")
    require(base.live_digest(cf, binding["id"]) == binding["releaseSha256"], "template_readback")
    require(api_values(cf) == after, "api_parameters_readback")
    service = base.api_service(session, config)
    if after[ACTIVATE] != "true":
        require(service["taskDefinition"] == service_before, "dormant_service_moved")
    require_steady(service, after)
    return {
        "changeSet": name,
        "imageDigest": after[IMAGE],
        "active": after[ACTIVATE] == "true",
        "apiService": base.shown(service),
    }


def require_steady(service: dict[str, Any], values: dict[str, str]) -> None:
    """The service is steady on what `values` say it runs: the image when active, the
    previous task definition when dormant."""
    if values[ACTIVATE] == "true":
        base.require_api_on(service, values[IMAGE])
        return
    require(service["taskDefinition"] == values[PREVIOUS], "dormant_service_binding")
    require(
        service["desired"] == service["running"] >= 1
        and service["deployments"] == 1
        and service["rollout"] == "COMPLETED",
        "api_not_steady",
    )


def registered_task(session: Any, config: Any, image: str) -> str:
    """The ApiTask the dormant step registered: API family, one container, the new image."""
    cf = session.client("cloudformation", config=config)
    binding = base.base_manifest()["stacks"][base.STACK]
    arn = cf.describe_stack_resource(StackName=binding["id"], LogicalResourceId="ApiTask")[
        "StackResourceDetail"
    ]["PhysicalResourceId"]
    require(TASK_DEFINITION.fullmatch(arn), "api_task_definition")
    task = session.client("ecs", config=config).describe_task_definition(taskDefinition=arn)[
        "taskDefinition"
    ]
    containers = task["containerDefinitions"]
    require(
        len(containers) == 1
        and containers[0]["name"] == "api"
        and containers[0]["image"].endswith("@" + image)
        and task["runtimePlatform"]["cpuArchitecture"] == "ARM64",
        "api_task_definition_binding",
    )
    return str(arn)


def require_quiet(session: Any, config: Any) -> None:
    """The processing queue is empty, as the reviewed release migrations required."""
    attributes = session.client("sqs", config=config).get_queue_attributes(
        QueueUrl=PROCESSING_QUEUE,
        AttributeNames=[
            "ApproximateNumberOfMessages",
            "ApproximateNumberOfMessagesNotVisible",
            "ApproximateNumberOfMessagesDelayed",
        ],
    )["Attributes"]
    require(
        len(attributes) == 3 and all(int(v) == 0 for v in attributes.values()),
        "processing_not_quiet_retry_later",
    )


def migrate(
    session: Any,
    config: Any,
    task_definition: str,
    image: str,
    revisions: list[str],
    state: dict[str, Any],
) -> dict[str, Any]:
    """Ask the starter to run the private migration task of `task_definition`, wait, and read
    its one result line. This tool never stops or retries the task (the starter stops it at
    its own 1200 s limit); an unclear outcome is for a human."""
    machine = session.client("stepfunctions", config=config)
    started = machine.start_execution(
        stateMachineArn=STARTER,
        name=f"deploy-{run_reference()}-{secrets.token_hex(4)}",
        input=json.dumps({"taskDefinition": task_definition}),
    )
    state["migrationStarted"] = True
    deadline = time.monotonic() + MIGRATION_WAIT
    while True:
        execution = machine.describe_execution(executionArn=started["executionArn"])
        if execution["status"] != "RUNNING":
            break
        require(time.monotonic() < deadline, "migration_still_running_inspect_without_retry")
        time.sleep(10)
    task_arn = execution_task(execution)
    if not task_arn:
        # A refused input never starts a task; a timeout or an ECS error may have stopped one.
        refused = execution.get("error") == "task_definition_not_api_family"
        require(
            False,
            "migration_task_not_started"
            if refused
            else "migration_task_unknown_inspect_without_retry",
        )
    result = task_result(session.client("logs", config=config), task_arn)
    if result.get("migration_committed") is True:
        state["migrated"] = True
    done = result.get("pipelineMigrationCompleted") is True
    if done and result.get("applied"):
        state["migrated"] = True
    applied = result.get("applied")
    already = applied == [] and result.get("toRevision") == revisions[-1]
    # Already at the head: an earlier run committed it. That run may have failed its catalog
    # check, so a human reads that run's result line before confirming (--migration-checked).
    require(
        not already or state.get("migrationChecked"),
        "database_already_at_head_check_then_rerun_with_migration_checked",
    )
    # The task migrates from the database's head: if an earlier run was cut short it may also
    # apply earlier spec'd revisions first. They passed the same checks; accept them.
    require(
        execution["status"] == "SUCCEEDED"
        and done
        and result.get("imageDigest") == image
        and result.get("toRevision") == revisions[-1]
        and isinstance(applied, list)
        and (applied[-len(revisions) :] == revisions or already)
        and (already or all(result.get(k) is True for k in EVIDENCE_KEYS)),
        "migration_failed_inspect_without_retry",
    )
    return {"task": task_arn.rsplit("/", 1)[1], **{k: result[k] for k in sorted(result)}}


def execution_task(execution: dict[str, Any]) -> str | None:
    """The task ARN from the execution's output, or from its error cause if it failed."""
    for field in ("output", "cause"):
        try:
            value = json.loads(execution.get(field) or "{}")
        except ValueError:
            continue
        arn = value.get("taskArn") or value.get("TaskArn") if isinstance(value, dict) else None
        if isinstance(arn, str) and TASK.fullmatch(arn):
            return arn
    return None


def task_result(logs: Any, task_arn: str) -> dict[str, Any]:
    """The task prints one JSON line of fixed labels; allow bounded log delivery lag."""
    stream = "runtime/api/" + task_arn.rsplit("/", 1)[1]
    deadline = time.monotonic() + 60
    while True:
        try:
            events = logs.get_log_events(
                logGroupName=LOG_GROUP, logStreamName=stream, startFromHead=True, limit=50
            )["events"]
        except Exception as error:  # noqa: BLE001
            if getattr(error, "response", {}).get("Error", {}).get("Code") != (
                "ResourceNotFoundException"
            ):
                raise
            events = []
        for event in reversed(events):
            try:
                value = json.loads(event.get("message", ""))
            except ValueError:
                continue
            if isinstance(value, dict) and "pipelineMigrationCompleted" in value:
                return value
        require(time.monotonic() < deadline, "migration_result_missing_inspect_without_retry")
        time.sleep(5)


def publish_image(session: Any, config: Any, artifacts: Path, source_sha: str) -> str:
    sealed = api_artifacts.verify(artifacts, source_sha)
    image = sealed["imageManifestDigest"]
    require(base.DIGEST.fullmatch(image), "sealed_image_digest")
    if not base.image_in_registry(session, config, image):
        base.upload_image(session, config, artifacts, image, image_tag(source_sha))
    require(base.image_in_registry(session, config, image), "image_readback")
    return str(image)


# --- worker ------------------------------------------------------------------------------------


def processing_template() -> bytes:
    """The reviewed Processing release template worker.json names (main's CDK synth equals it:
    infra/test/p6-001-release.test.ts)."""
    path = ROOT / "infra" / WORKER["processingRelease"] / "Processing.release.template.json"
    return path.read_bytes()


def processing_sha() -> str:
    return str(base.sha(base.canonical(json.loads(processing_template()))))


def processing_stack(cf: Any) -> dict[str, Any]:
    found: dict[str, Any] = cf.describe_stacks(StackName=WORKER["stackId"])["Stacks"][0]
    require(found["StackId"] == WORKER["stackId"], "processing_stack_binding")
    return found


def processing_current(cf: Any) -> bool:
    """The Processing stack is stable on the reviewed release template."""
    found = processing_stack(cf)
    return found["StackStatus"] in STABLE and base.live_digest(cf, WORKER["stackId"]) == (
        processing_sha()
    )


def worker_values(cf: Any) -> dict[str, str]:
    found = processing_stack(cf)
    values = {p["ParameterKey"]: str(p.get("ParameterValue")) for p in found.get("Parameters", [])}
    require(LIVE_KEY.fullmatch(values.get(WORKER_KEY, "")), "live_worker_key")
    return values


def worker_code(session: Any, config: Any) -> str:
    """The CodeSha256 both functions run now (they run one package, so it must be the same)."""
    lam = session.client("lambda", config=config)
    codes = {
        str(lam.get_function_configuration(FunctionName=f).get("CodeSha256"))
        for f in sorted(WORKER["functions"].values())
    }
    require(len(codes) == 1, "worker_functions_differ")
    return codes.pop()


def upload_worker(session: Any, config: Any, artifacts: Path, sealed: dict[str, Any]) -> bool:
    """Put the sealed ZIP under p6-002-worker/<sha256>.zip. Upload first with If-None-Match: a
    HEAD of a missing key answers 403 without s3:ListBucket, which the role does not have.
    Only if the key exists (412) is it read back, and reused only if byte-identical (size and
    checksum); nothing is ever overwritten. True when uploaded, False when reused."""
    from botocore.exceptions import ClientError

    body = (artifacts / worker_artifacts.ARCHIVE).read_bytes()
    target = {
        "Bucket": WORKER["packageBucket"],
        "Key": sealed["packageKey"],
        "ExpectedBucketOwner": ACCOUNT,
    }
    s3 = session.client("s3", config=config)
    try:
        s3.put_object(**target, Body=body, ChecksumSHA256=sealed["codeSha256"], IfNoneMatch="*")
        return True
    except ClientError as error:
        code = error.response.get("Error", {}).get("Code")
        status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        require(code == "PreconditionFailed" or status == 412, "worker_package_upload")
    head = s3.head_object(**target, ChecksumMode="ENABLED")
    require(head.get("ContentLength") == len(body), "existing_worker_package_differs")
    require(head.get("ChecksumSHA256") == sealed["codeSha256"], "existing_worker_package_differs")
    return False


def describe_worker_change_set(cf: Any, change_id: str) -> tuple[dict[str, Any], dict, dict]:
    """All pages of the change set with property values (Target.Path needs them)."""
    pages, token = [], None
    while True:
        kwargs: dict[str, Any] = {
            "StackName": WORKER["stackId"],
            "ChangeSetName": change_id,
            "IncludePropertyValues": True,
        }
        if token:
            kwargs["NextToken"] = token
        page = cf.describe_change_set(**kwargs)
        pages.append(page)
        token = page.get("NextToken")
        if not token:
            break
    changes: dict[str, tuple[str, str]] = {}
    details: dict[str, list[Any]] = {}
    for page in pages:
        for item in page.get("Changes", []):
            rc = item["ResourceChange"]
            changes[rc["LogicalResourceId"]] = (rc["Action"], rc.get("Replacement", "False"))
            details[rc["LogicalResourceId"]] = rc.get("Details") or []
    return pages[0], changes, details


def update_worker(
    session: Any,
    config: Any,
    before: str,
    after: str,
    reference: str,
    code_sha: str | None = None,
    state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One Processing change set that moves WorkerPackageKey from `before` to `after`: the live
    template reused (it must be the reviewed release template), every other parameter
    unchanged, only the two functions' Code.S3Key changing (their schedule and permission may
    be listed for re-evaluation, never changed), run by the worker execution role. With
    `code_sha`, both functions must report it after the update. `state["workerExecuted"]` is
    set just before the change set runs; a refused change set is deleted and moves nothing."""
    require(worker_artifacts.KEY.fullmatch(before), "worker_before_key")
    require(worker_artifacts.KEY.fullmatch(after) and after != before, "worker_after_key")
    cf = session.client("cloudformation", config=config)
    require(processing_current(cf), "processing_release_pending_use_attended_release")
    previous = worker_values(cf)
    require(previous[WORKER_KEY] == before, "worker_not_on_source")
    definitions = json.loads(processing_template())["Parameters"]
    require(set(previous) == set(definitions), "processing_parameters")
    name = f"deploy-worker-{secrets.token_hex(4)}"
    created = cf.create_change_set(
        StackName=WORKER["stackId"],
        ChangeSetName=name,
        ChangeSetType="UPDATE",
        UsePreviousTemplate=True,
        Parameters=[
            {"ParameterKey": key, "ParameterValue": after}
            if key == WORKER_KEY
            else {"ParameterKey": key, "UsePreviousValue": True}
            for key in definitions
        ],
        Capabilities=["CAPABILITY_NAMED_IAM"],
        Description=reference,
        RoleARN=WORKER["executionRoleArn"],
    )
    try:
        check_worker_change_set(cf, created["Id"], name, definitions, previous, after)
    except BaseException:
        try:
            cf.delete_change_set(StackName=WORKER["stackId"], ChangeSetName=name)
        except Exception:  # noqa: BLE001  (best effort; the refusal is what matters)
            pass
        raise
    if state is not None:
        state["workerExecuted"] = True
    cf.execute_change_set(StackName=WORKER["stackId"], ChangeSetName=name)
    return wait_for_worker(session, config, after, name, code_sha)


def check_worker_change_set(
    cf: Any,
    change_id: str,
    name: str,
    definitions: dict[str, Any],
    previous: dict[str, str],
    after: str,
) -> None:
    deadline = time.monotonic() + CHANGE_SET_WAIT
    while True:
        change, changes, details = describe_worker_change_set(cf, change_id)
        if change["Status"] not in {"CREATE_PENDING", "CREATE_IN_PROGRESS"}:
            break
        require(time.monotonic() < deadline, "change_set_deadline")
        time.sleep(3)
    require(change["Status"] == "CREATE_COMPLETE", "change_set_failed")
    require(change["ExecutionStatus"] == "AVAILABLE", "change_set_not_executable")
    functions, dependents = set(WORKER["functions"]), set(WORKER["dependents"])
    require(functions <= set(changes) <= functions | dependents, "worker_change_set_resources")
    for logical in functions:
        require(changes[logical] == ("Modify", "False"), "worker_change_set_function")
        paths = {d.get("Target", {}).get("Path") for d in details[logical]}
        require(paths == {"/Properties/Code/S3Key"}, "worker_change_set_property")
    for logical in set(changes) & dependents:
        # Listed only because they reference a function's ARN; the ARN does not change.
        require(
            changes[logical][0] == "Modify"
            and changes[logical][1] in {"False", "Conditional"}
            and bool(details[logical])
            and all(d.get("Evaluation") == "Dynamic" for d in details[logical]),
            "worker_change_set_dependent",
        )
    require(
        base.live_digest(cf, WORKER["stackId"], name) == processing_sha(), "change_set_template"
    )
    require(
        {p["ParameterKey"] for p in change.get("Parameters", [])} == set(definitions),
        "change_set_parameters",
    )
    for parameter in change["Parameters"]:
        key, value = parameter["ParameterKey"], parameter.get("ParameterValue")
        expected = after if key == WORKER_KEY else previous.get(key)
        require(value == expected, "change_set_parameter_value")


def settle_processing(cf: Any) -> str:
    """Wait (bounded) until the Processing stack is not mid-update; its status."""
    deadline = time.monotonic() + WORKER_STACK_WAIT
    while True:
        status = str(processing_stack(cf)["StackStatus"])
        if not status.endswith("_IN_PROGRESS"):
            return status
        require(time.monotonic() < deadline, "worker_stack_busy")
        time.sleep(10)


def settle_functions(session: Any, config: Any) -> dict[str, dict[str, Any]]:
    """Wait (bounded) until neither function has a code update in progress."""
    lam = session.client("lambda", config=config)
    found: dict[str, dict[str, Any]] = {}
    deadline = time.monotonic() + FUNCTION_WAIT
    for function in sorted(WORKER["functions"].values()):
        while True:
            found[function] = lam.get_function_configuration(FunctionName=function)
            if found[function].get("LastUpdateStatus") != "InProgress":
                break
            require(time.monotonic() < deadline, "worker_function_update_deadline")
            time.sleep(5)
    return found


def wait_for_worker(
    session: Any, config: Any, after: str, name: str, code_sha: str | None
) -> dict[str, Any]:
    cf = session.client("cloudformation", config=config)
    try:
        status = settle_processing(cf)
    except ValueError:
        raise ValueError("worker_stack_update_deadline") from None
    require(status == "UPDATE_COMPLETE", "worker_stack_update_failed")
    require(base.live_digest(cf, WORKER["stackId"]) == processing_sha(), "worker_template_readback")
    require(worker_values(cf)[WORKER_KEY] == after, "worker_parameter_readback")
    functions: dict[str, str] = {}
    for function, found in settle_functions(session, config).items():
        require(
            found.get("State") == "Active" and found.get("LastUpdateStatus") == "Successful",
            "worker_function_not_active",
        )
        require(code_sha is None or found.get("CodeSha256") == code_sha, "worker_code_readback")
        functions[function] = str(found.get("CodeSha256"))
    return {"changeSet": name, "packageKey": after, "functionCode": functions}


def restore_worker(session: Any, config: Any, state: dict[str, Any], reference: str) -> None:
    """Return the worker to the package it ran before this run. Waits out a still-running
    update first (a timed-out step may leave one), then undoes a completed move; a failed
    update CloudFormation already rolled back needs nothing. Both functions must then run the
    code they ran before."""
    cf = session.client("cloudformation", config=config)
    settle_processing(cf)
    settle_functions(session, config)
    now = worker_values(cf)[WORKER_KEY]
    if now != state["previousWorker"]:
        update_worker(
            session, config, now, state["previousWorker"], reference, state["previousCode"]
        )
    else:
        require(worker_code(session, config) == state["previousCode"], "worker_code_readback")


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


def wait_web(session: Any, identifier: str, deadline_seconds: int = WEB_WAIT) -> None:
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


def publish_web(session: Any, artifacts: Path, source_sha: str, state: dict[str, Any]) -> str:
    """Publish the sealed website; `state["webDeployment"]` names the new deployment as soon
    as it exists, so a rollback can wait for it to finish before routing back."""
    from phase4_publish import publish_frontend

    sealed = frontend_release.verify(artifacts, source_sha)
    result = publish_frontend(
        session,
        artifacts / frontend_release.ARCHIVE,
        sealed["archiveSha256"],
        sealed["deploymentZipSha256"],
    )
    identifier = str(result["deploymentId"])
    require(re.fullmatch(r"[a-z0-9]{10}", identifier), "web_deployment_id")
    state["webDeployment"] = identifier
    wait_web(session, identifier)
    return identifier


def settle_web(session: Any, identifier: str, deadline_seconds: int = WEB_WAIT) -> None:
    """Wait until a deployment is finished either way. Amplify routes the alias to a
    deployment when it succeeds, so routing back before then could be undone."""
    deadline = time.monotonic() + deadline_seconds
    while True:
        value = gen3(
            session,
            "get-deployment",
            {"AppName": APP, "EnvironmentName": "production", "DeploymentId": identifier},
        )
        if value["Status"] not in {"QUEUED", "IN_PROGRESS"}:
            return
        require(time.monotonic() < deadline, "web_deployment_still_running")
        time.sleep(5)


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


def healthy(attempts: int = 6, pause: float = 15, urls: tuple[str, ...] = HEALTH) -> bool:
    """The endpoints answer 200; a cold start may need a retry."""
    for attempt in range(attempts):
        if all(status(url) == 200 for url in urls):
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
    migration_checked: bool = False,
    worker_artifacts_dir: Path | None = None,
) -> dict[str, Any]:
    reference = f"DEPLOY-RUN-{run_reference()}"
    planned = plan(session, config, source_sha, allow_older)
    result: dict[str, Any] = {"sourceSha": source_sha, "plan": planned}
    cf = session.client("cloudformation", config=config)
    before = api_values(cf)
    previous_web = live_web_deployment(session)
    result["previousWebDeployment"] = previous_web
    result["migrationChecked"] = migration_checked
    state: dict[str, Any] = {"migrationChecked": migration_checked}
    # The worker is checked before anything moves (and before its upload): a worker change
    # while Processing is not on the reviewed template refuses the whole run (the API and the
    # worker come from one commit and must not drift apart again).
    require(worker_artifacts_dir is not None, "worker_artifacts_required")
    assert worker_artifacts_dir is not None
    previous_worker = planned["liveWorkerPackageKey"]
    package = worker_artifacts.verify(worker_artifacts_dir, source_sha)
    worker_changes = package["packageKey"] != previous_worker
    require(
        not worker_changes or planned["processingTemplate"] == "release",
        "processing_release_pending_use_attended_release",
    )
    state["previousWorker"] = previous_worker
    state["previousCode"] = worker_code(session, config)
    uploaded = upload_worker(session, config, worker_artifacts_dir, package)
    result["workerPackage"] = {
        **{k: package[k] for k in ("packageKey", "zipSha256", "bytes")},
        "uploaded": uploaded,
    }
    result["previousWorkerPackageKey"] = previous_worker
    try:
        if planned["apiChanged"]:
            image = publish_image(session, config, api_artifacts_dir, source_sha)
            if planned["migrations"]:
                require(image != before[IMAGE], "migration_needs_new_image")
                result["api"] = migrate_then_activate(
                    session, config, before, image, planned["migrations"], reference, state
                )
            elif image != before[IMAGE]:
                require_time(BEFORE_API, "too_little_session_time_for_api")
                result["api"] = update_api(
                    session, config, "api", before, {**before, IMAGE: image}, reference, state
                )
            require(healthy(urls=API_HEALTH), "health_failed_after_api")
        if worker_changes:
            require_time(BEFORE_WORKER, "too_little_session_time_for_worker")
            result["worker"] = update_worker(
                session,
                config,
                previous_worker,
                package["packageKey"],
                reference,
                package["codeSha256"],
                state,
            )
            require(healthy(urls=API_HEALTH), "health_failed_after_worker")
        require_time(
            BEFORE_WEB + (WORKER_MOVE if worker_changes else 0), "too_little_session_time_for_web"
        )
        result["webDeployment"] = publish_web(session, web_artifacts_dir, source_sha, state)
        require(healthy(), "health_failed_after_web")
    except BaseException as error:
        result["failed"] = label(error)
        if "migration" in state:
            result["migration"] = state["migration"]
        result["rolledBack"] = roll_back(session, config, before, previous_web, state, reference)
        print(json.dumps(result, indent=1, sort_keys=True))
        raise SystemExit(1) from None
    result["completed"] = True
    return result


def migrate_then_activate(
    session: Any,
    config: Any,
    before: dict[str, str],
    image: str,
    revisions: list[str],
    reference: str,
    state: dict[str, Any],
) -> dict[str, Any]:
    """Two-step API rollout around a forward-only migration: register the new image while
    the service keeps the old one (dormant), migrate with the new image's own code, then move
    the service. Old code keeps running on the migrated database until activation, so every
    migration must be additive (its spec and review say so)."""
    require_time(BEFORE_MIGRATION_API, "too_little_session_time_for_migration")
    require_quiet(session, config)
    service = base.api_service(session, config)
    dormant = {IMAGE: image, ACTIVATE: "false", PREVIOUS: service["taskDefinition"]}
    report: dict[str, Any] = {}
    report["dormant"] = update_api(session, config, "api", before, dormant, reference, state)
    task = registered_task(session, config, image)
    report["migration"] = state["migration"] = migrate(
        session, config, task, image, revisions, state
    )
    active = {**dormant, ACTIVATE: "true"}
    report["activated"] = update_api(session, config, "api", dormant, active, reference, state)
    return report


def roll_back(
    session: Any,
    config: Any,
    before: dict[str, str],
    previous_web: str,
    state: dict[str, Any],
    reference: str,
) -> dict[str, Any]:
    """Undo what moved, newest first: the website, the worker, then the API. Each part is tried even
    if the other fails; the report says which ones are back. The database is never rolled
    back: a migration that committed stays (forward-only, additive), and the previous image
    runs on it."""
    report: dict[str, Any] = {}
    if "webDeployment" in state:
        try:
            settle_web(session, state["webDeployment"])
            # Always route back (idempotent): Amplify may move the alias just after success.
            route_web(session, previous_web)
            report["web"] = "restored"
        except BaseException as error:
            report["web"] = "failed:" + label(error)
    if state.get("workerExecuted"):
        try:
            restore_worker(session, config, state, reference)
            report["worker"] = "restored"
        except BaseException as error:
            report["worker"] = "failed:" + label(error)
    if state.get("apiExecuted"):
        try:
            cf = session.client("cloudformation", config=config)
            now = api_values(cf)
            if now != before:
                # A failed stack update rolls itself back; only a completed one is undone.
                update_api(session, config, "rollback", now, before, reference)
            report["api"] = "restored"
        except BaseException as error:
            report["api"] = "failed:" + label(error)
    if state.get("migrationStarted"):
        report["database"] = "migrated_forward" if state.get("migrated") else "check_migration"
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
    running.add_argument("--worker-artifacts", type=Path, required=True)
    running.add_argument("--migration-checked", action="store_true")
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
            args.migration_checked,
            args.worker_artifacts,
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
