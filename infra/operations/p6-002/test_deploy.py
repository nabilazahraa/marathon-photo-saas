"""P6-002 deploy pipeline tests. No AWS or network calls: local fakes only."""

from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

import deploy
import test_api_release as fakes  # P5-010 fakes (sys.path set by deploy)

# The fakes serve the templates the stacks now run (P6-002 part 2 release).
fakes.TEMPLATES = deploy.RELEASE

OLD, NEW = fakes.OLD, fakes.NEW
LIVE = "a" * 40
SOURCE = "b" * 40
WEB_OLD, WEB_NEW = "oldweb0001", "newweb0002"
REAL_PUBLISH_WEB = deploy.publish_web


def expires_in(seconds: int) -> str:
    return (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat()


PREVIOUS0 = "value-Phase4PreviousApiTaskArn"
FAMILY = "arn:aws:ecs:us-east-1:089296488629:task-definition/marathon-photo-dev-api"
TASK_ARN = "arn:aws:ecs:us-east-1:089296488629:task/marathon-photo-dev/" + "e" * 32
EVIDENCE = {k: True for k in deploy.EVIDENCE_KEYS}


def values(image: str, active: str = "true", previous: str = PREVIOUS0) -> dict[str, str]:
    return {deploy.IMAGE: image, deploy.ACTIVATE: active, deploy.PREVIOUS: previous}


class Session(fakes.FakeSession):
    """The P5-010 fakes plus what a migration deploy touches. Change sets list what the
    parameters would really change; the service only moves when the API ends up active."""

    def __init__(self) -> None:
        super().__init__(OLD)
        self.ecr.describe_images = self.describe_images  # type: ignore[attr-defined]
        self.cf.delete_change_set = self.delete_change_set  # type: ignore[attr-defined]
        self.cf.describe_stack_resource = self.describe_stack_resource  # type: ignore[attr-defined]
        self.real_describe_change_set = self.cf.describe_change_set
        self.cf.describe_change_set = self.describe_change_set  # type: ignore[method-assign]
        self.cf.on_execute = self.on_execute
        self.real_get_template = self.cf.get_template
        self.cf.get_template = self.get_template  # type: ignore[method-assign]
        self.real_execute = self.cf.execute_change_set
        self.cf.execute_change_set = self.execute_change_set  # type: ignore[method-assign]
        self.ecs.describe_task_definition = self.describe_task_definition  # type: ignore[method-assign]
        self.image_tags = {OLD: ["p4-009-api-aaaaaaa"]}
        self.deleted: list[str] = []
        self.extra_entries: dict[str, tuple[str, str]] = {}
        self.registered = 0  # ApiTask revision registered by the last image change
        self.queue = {
            "ApproximateNumberOfMessages": "0",
            "ApproximateNumberOfMessagesNotVisible": "0",
            "ApproximateNumberOfMessagesDelayed": "0",
        }
        self.executions: list[dict[str, Any]] = []
        self.execution_status = "SUCCEEDED"
        self.task_line: dict[str, Any] | None = None
        self.on_migrate: Any = None

    def client(self, name: str, config: Any = None) -> Any:
        if name in {"sqs", "stepfunctions", "logs"}:
            return self
        return super().client(name, config)

    def describe_images(self, imageIds: list[dict[str, str]], **kwargs: Any) -> dict[str, Any]:
        digest = imageIds[0]["imageDigest"]
        return {"imageDetails": [{"imageTags": self.image_tags.get(digest, [])}]}

    def delete_change_set(self, StackName: str, ChangeSetName: str) -> None:
        self.deleted.append(ChangeSetName)

    def get_template(self, StackName: str, **kwargs: Any) -> dict[str, Any]:
        # A change set that sends a template body proposes that template.
        body = self.cf.requests[-1].get("TemplateBody") if self.cf.requests else None
        if "ChangeSetName" in kwargs and body and self.cf.change_template is None:
            return {"TemplateBody": body}
        return self.real_get_template(StackName, **kwargs)  # type: ignore[no-any-return]

    def execute_change_set(self, StackName: str, ChangeSetName: str) -> None:
        body = self.cf.requests[-1].get("TemplateBody")
        if body:
            self.cf.templates["HostedRuntime"] = json.loads(body)
        self.real_execute(StackName, ChangeSetName)

    def describe_change_set(self, **kwargs: Any) -> dict[str, Any]:
        answer = self.real_describe_change_set(**kwargs)
        # What CloudFormation would change follows the request, not a tampered answer.
        after = dict(self.cf.values)
        for item in self.cf.requests[-1]["Parameters"]:
            if not item.get("UsePreviousValue"):
                after[item["ParameterKey"]] = item["ParameterValue"]
        entries: dict[str, tuple[str, str]] = {}
        if after.get(deploy.IMAGE) != self.cf.values[deploy.IMAGE]:
            entries["ApiTask"] = ("Modify", "True")
        moves = after.get(deploy.ACTIVATE) == "true" and (
            "ApiTask" in entries or self.cf.values[deploy.ACTIVATE] != "true"
        )
        if moves:
            entries["ApiService"] = ("Modify", "False")
        entries.update(self.extra_entries)
        answer["Changes"] = [
            {"ResourceChange": {"LogicalResourceId": k, "Action": a, "Replacement": r}}
            for k, (a, r) in entries.items()
        ]
        return answer

    def on_execute(self, image: str) -> None:
        if self.cf.values[deploy.ACTIVATE] == "true":
            if not self.ecs.image == image or self.registered:
                self.ecs.move_to(image)
            self.registered = 0
        else:
            self.registered = self.ecs.revision + 10

    def describe_stack_resource(self, StackName: str, LogicalResourceId: str) -> dict[str, Any]:
        assert LogicalResourceId == "ApiTask"
        return {"StackResourceDetail": {"PhysicalResourceId": f"{FAMILY}:{self.registered}"}}

    def describe_task_definition(self, taskDefinition: str) -> dict[str, Any]:
        dormant = self.registered and taskDefinition == f"{FAMILY}:{self.registered}"
        image = self.cf.values[deploy.IMAGE] if dormant else self.ecs.image
        return {
            "taskDefinition": {
                "runtimePlatform": {"cpuArchitecture": "ARM64"},
                "containerDefinitions": [
                    {
                        "name": "api",
                        "image": "089296488629.dkr.ecr.us-east-1.amazonaws.com/x@" + image,
                        "environment": [{"name": n, "value": "v"} for n in self.ecs.environment],
                    }
                ],
            }
        }

    # SQS, Step Functions and CloudWatch Logs
    def get_queue_attributes(self, QueueUrl: str, AttributeNames: list[str]) -> dict[str, Any]:
        assert QueueUrl == deploy.PROCESSING_QUEUE
        return {"Attributes": dict(self.queue)}

    def start_execution(self, stateMachineArn: str, name: str, input: str) -> dict[str, Any]:
        assert stateMachineArn == deploy.STARTER
        self.executions.append(json.loads(input))
        if self.on_migrate:
            self.on_migrate()
        return {"executionArn": "execution-1"}

    def describe_execution(self, executionArn: str) -> dict[str, Any]:
        if self.execution_status == "SUCCEEDED":
            return {"status": "SUCCEEDED", "output": json.dumps({"taskArn": TASK_ARN})}
        if self.execution_status == "RUNNING":
            return {"status": "RUNNING"}
        return {"status": self.execution_status, "cause": json.dumps({"TaskArn": TASK_ARN})}

    def get_log_events(self, **kwargs: Any) -> dict[str, Any]:
        assert kwargs["logGroupName"] == deploy.LOG_GROUP
        assert kwargs["logStreamName"] == "runtime/api/" + "e" * 32
        line = self.task_line
        return {"events": [{"message": json.dumps(line)}] if line is not None else []}


class Git:
    """Stands in for the repository: LIVE and SOURCE on main, SOURCE the tip, LIVE before it."""

    def __init__(self) -> None:
        self.api, self.migrations = True, False
        self.main = {LIVE, SOURCE}
        self.tip = SOURCE
        self.revisions = ["0030"]

    def migration_plan(self, live: str, source: str) -> list[str]:
        return list(self.revisions) if self.migrations and (live, source) == (LIVE, SOURCE) else []

    def patches(self) -> list[Any]:
        return [
            mock.patch.object(deploy, "migration_plan", self.migration_plan),
            mock.patch.object(deploy, "on_main", lambda sha: sha in self.main),
            mock.patch.object(deploy, "resolve", self.resolve),
            mock.patch.object(deploy, "is_ancestor", lambda old, new: (old, new) == (LIVE, SOURCE)),
            mock.patch.object(deploy, "changed", self.changed),
        ]

    def resolve(self, prefix: str) -> str | None:
        if prefix == deploy.MAIN:
            return self.tip
        return LIVE if LIVE.startswith(prefix) else None

    def changed(self, old: str, new: str, paths: tuple[str, ...]) -> bool:
        return self.migrations if paths == deploy.MIGRATION_INPUTS else self.api or self.migrations


class Web:
    def __init__(self) -> None:
        self.route = WEB_OLD
        self.published: list[str] = []
        self.routed: list[str] = []
        self.publish_fails = False
        self.statuses: list[str] = []  # get-deployment answers, then SUCCEEDED
        self.source_type = "PREBUILT_ARTIFACT"

    def gen3(self, session: Any, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        if action == "list-aliases":
            routing = [{"DeploymentId": self.route, "Weight": 100}]
            return {"Aliases": [{"Type": "ENVIRONMENT", "RoutingConfig": routing}]}
        if action == "update-alias-routing":
            self.route = payload["RoutingConfig"][0]["DeploymentId"]
            self.routed.append(self.route)
            return {}
        if action == "get-deployment":
            status = self.statuses.pop(0) if self.statuses else "SUCCEEDED"
            if status == "SUCCEEDED":
                self.route = payload["DeploymentId"]  # Amplify routes on success
            source = {"ManualUploadSource": {"SourceType": self.source_type}}
            return {"Status": status, "SourceConfig": source}
        raise AssertionError(action)

    def publish(self, session: Any, artifacts: Path, source_sha: str, state: Any) -> str:
        if self.publish_fails:
            raise ValueError("web_deployment_failed")
        state["webDeployment"] = WEB_NEW
        self.published.append(source_sha)
        self.route = WEB_NEW
        return WEB_NEW


KEY_OLD = "p6-002-worker/" + "1" * 64 + ".zip"
KEY_NEW = "p6-002-worker/" + "2" * 64 + ".zip"
CODE_OLD, CODE_NEW = "code-old", "code-new"


class Worker:
    """Stands in for the Processing stack in run(): its package key, whether it runs the
    reviewed template, and the worker steps (their own tests are in WorkerUnit)."""

    def __init__(self) -> None:
        self.live = KEY_OLD
        self.package = KEY_OLD  # the sealed package; KEY_OLD means the worker is unchanged
        self.current = True
        self.moves: list[tuple[str, str]] = []
        self.fail_after_move = False
        self.uploaded: list[str] = []
        self.verified: list[str] = []
        self.restores = 0

    def values(self, cf: Any) -> dict[str, str]:
        return {deploy.WORKER_KEY: self.live}

    def processing_current(self, cf: Any) -> bool:
        return self.current

    def verify(self, artifacts: Path, source_sha: str) -> dict[str, Any]:
        self.verified.append(source_sha)
        return {
            "packageKey": self.package,
            "zipSha256": self.package[-68:-4],
            "bytes": 1,
            "codeSha256": CODE_NEW if self.package == KEY_NEW else CODE_OLD,
        }

    def code(self, session: Any, config: Any) -> str:
        return CODE_NEW if self.live == KEY_NEW else CODE_OLD

    def upload(self, session: Any, config: Any, artifacts: Path, sealed: dict[str, Any]) -> bool:
        self.uploaded.append(sealed["packageKey"])
        return True

    def update(
        self,
        session: Any,
        config: Any,
        before: str,
        after: str,
        reference: str,
        code_sha: str | None = None,
        state: Any = None,
    ) -> dict[str, Any]:
        assert self.live == before
        if state is not None:
            state["workerExecuted"] = True
        self.live = after
        self.moves.append((before, after))
        if self.fail_after_move and after == KEY_NEW:
            raise ValueError("worker_code_readback")
        return {"changeSet": "deploy-worker-00000000", "packageKey": after}

    def restore(self, session: Any, config: Any, state: dict[str, Any], reference: str) -> None:
        self.restores += 1
        assert state["previousCode"] == CODE_OLD
        if self.live != state["previousWorker"]:
            self.update(session, config, self.live, state["previousWorker"], reference)


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.git = Git()
        self.web = Web()
        self.worker = Worker()
        self.health: list[bool] = []
        self.health_urls: list[tuple[str, ...]] = []
        environment = {
            "GITHUB_RUN_ID": "123",
            "GITHUB_RUN_ATTEMPT": "1",
            "DEPLOY_CREDENTIALS_EXPIRE": expires_in(7100),
        }
        patches = [
            *self.git.patches(),
            mock.patch.object(deploy, "gen3", self.web.gen3),
            mock.patch.object(deploy, "publish_web", self.web.publish),
            mock.patch.object(deploy, "worker_values", self.worker.values),
            mock.patch.object(deploy, "processing_current", self.worker.processing_current),
            mock.patch.object(deploy.worker_artifacts, "verify", self.worker.verify),
            mock.patch.object(deploy, "worker_code", self.worker.code),
            mock.patch.object(deploy, "upload_worker", self.worker.upload),
            mock.patch.object(deploy, "update_worker", self.worker.update),
            mock.patch.object(deploy, "restore_worker", self.worker.restore),
            mock.patch.object(deploy, "healthy", self.healthy),
            mock.patch.object(deploy.time, "sleep", lambda s: None),
            mock.patch.dict(deploy.os.environ, environment),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def healthy(self, attempts: int = 6, pause: float = 15, urls: Any = deploy.HEALTH) -> bool:
        self.health_urls.append(urls)
        return self.health.pop(0) if self.health else True


class Plan(Base):
    def test_reports_live_source_and_api_change(self) -> None:
        result = deploy.plan(Session(), None, SOURCE, False)
        self.assertEqual(
            result,
            {
                "liveApiSource": LIVE,
                "liveImageDigest": OLD,
                "apiChanged": True,
                "migrations": [],
                "hostedRuntimeTemplate": "release",
                "liveWorkerPackageKey": KEY_OLD,
                "processingTemplate": "release",
            },
        )
        self.worker.current = False
        self.assertEqual(
            deploy.plan(Session(), None, SOURCE, False)["processingTemplate"], "release_pending"
        )
        self.worker.current = True
        self.git.migrations = True
        self.assertEqual(deploy.plan(Session(), None, SOURCE, False)["migrations"], ["0030"])
        self.git.migrations = False
        self.git.api = False
        self.assertFalse(deploy.plan(Session(), None, SOURCE, False)["apiChanged"])

    def test_refusals(self) -> None:
        self.git.main.discard(SOURCE)
        with self.assertRaisesRegex(ValueError, "^source_not_on_main$"):
            deploy.plan(Session(), None, SOURCE, False)
        self.git.main.add(SOURCE)
        session = Session()
        session.image_tags[OLD] = ["p5-007-download-aaaaaaa", "latest"]
        with self.assertRaisesRegex(ValueError, "^live_api_source_unknown$"):
            deploy.plan(session, None, SOURCE, False)

    def test_live_source_must_be_a_main_commit(self) -> None:
        self.git.main.discard(LIVE)
        with self.assertRaisesRegex(ValueError, "^live_api_source_unknown$"):
            deploy.plan(Session(), None, SOURCE, False)

    def test_only_the_newest_main_commit_without_allow_older(self) -> None:
        newer = "d" * 40
        self.git.main.add(newer)
        self.git.tip = newer
        with self.assertRaisesRegex(ValueError, "^not_newest_main_use_allow_older$"):
            deploy.plan(Session(), None, SOURCE, False)
        self.assertTrue(deploy.plan(Session(), None, SOURCE, True)["apiChanged"])

    def test_older_than_live_needs_allow_older_and_never_crosses_a_migration(self) -> None:
        older = "c" * 40
        self.git.main.add(older)
        self.git.tip = older  # even as the tip, it is older than the running API
        with self.assertRaisesRegex(ValueError, "^older_than_live_use_allow_older$"):
            deploy.plan(Session(), None, older, False)
        self.assertTrue(deploy.plan(Session(), None, older, True)["apiChanged"])
        self.git.migrations = True  # the running image has a schema the older commit lacks
        with self.assertRaisesRegex(ValueError, "^older_schema_refused$"):
            deploy.plan(Session(), None, older, True)

    def test_stack_state(self) -> None:
        session = Session()
        session.cf.status = "UPDATE_ROLLBACK_COMPLETE"  # back on its template after a failure
        self.assertEqual(deploy.plan(session, None, SOURCE, False)["liveImageDigest"], OLD)
        session.cf.status = "UPDATE_IN_PROGRESS"
        with self.assertRaisesRegex(ValueError, "^stack_not_stable$"):
            deploy.plan(session, None, SOURCE, False)
        session = Session()
        session.cf.templates["Application"]["Resources"]["Extra"] = {"Type": "AWS::SQS::Queue"}
        with self.assertRaisesRegex(ValueError, "^base_template_application$"):
            deploy.plan(session, None, SOURCE, False)

    def test_release_template_file_is_hash_bound(self) -> None:
        import shutil
        import tempfile
        from pathlib import Path
        from unittest import mock

        with tempfile.TemporaryDirectory() as temp:
            release = Path(temp) / "release"
            shutil.copytree(deploy.RELEASE, release)
            path = release / "HostedRuntime.release.template.json"
            document = json.loads(path.read_bytes())
            document["Parameters"]["Phase4ActivateApi"]["Default"] = "true"
            path.write_text(json.dumps(document))
            with mock.patch.object(deploy, "RELEASE", release):
                with self.assertRaisesRegex(ValueError, "^base_template_file$"):
                    deploy.release_parameters()

    def test_image_tags_name_their_commit(self) -> None:
        for tag, commit in (
            ("p4-009-api-c324380", "c324380"),
            ("p5-010-api-e037960", "e037960"),
            (f"deploy-api-{SOURCE}-48690-2", SOURCE),
        ):
            match = deploy.IMAGE_TAG.fullmatch(tag)
            self.assertIsNotNone(match, tag)
            assert match is not None
            self.assertEqual(match.group(1), commit)
        for tag in ("p5-007-download-58f81d7", "latest", "api-xyz1234"):
            self.assertIsNone(deploy.IMAGE_TAG.fullmatch(tag), tag)


# HostedRuntime's current release template (P6-010, unchanged by the branding cleanup
# release) and an earlier one (P6-009) to exercise the switch and ride mechanics with.
PREVIOUS_RUNTIME = json.loads(
    (deploy.HERE.parent / "p6-009/release/HostedRuntime.release.template.json").read_bytes()
)
RELEASE_RUNTIME = json.loads((deploy.RELEASE / "HostedRuntime.release.template.json").read_bytes())


def manifest_with_previous_runtime() -> dict[str, Any]:
    """The release manifest as if HostedRuntime's base were the P6-009 template. The branding
    cleanup release leaves HostedRuntime as it is (base equals release), so the mechanics for a
    release that does change it are exercised against this manifest."""
    manifest: dict[str, Any] = json.loads(deploy.base.BASE_MANIFEST_PATH.read_bytes())
    manifest["stacks"][deploy.base.STACK]["baseSha256"] = deploy.base.sha(
        deploy.base.canonical(PREVIOUS_RUNTIME)
    )
    return manifest


class PreviousRuntime(Base):
    def setUp(self) -> None:
        super().setUp()
        patcher = mock.patch.object(deploy.base, "base_manifest", manifest_with_previous_runtime)
        patcher.start()
        self.addCleanup(patcher.stop)


class CurrentRelease(Base):
    """The branding cleanup release: HostedRuntime's base and release are both the P6-010
    template, so a stack still on the P6-009 one is refused like any other drift."""

    def test_hostedruntime_base_is_its_release(self) -> None:
        binding = deploy.base.base_manifest()["stacks"][deploy.base.STACK]
        self.assertEqual(binding["baseSha256"], binding["releaseSha256"])
        self.assertEqual(deploy.RELEASE, deploy.HERE.parent / "branding-cleanup" / "release")

    def test_the_p6_009_hostedruntime_is_refused(self) -> None:
        session = Session()
        session.ecr.digests.add(NEW)
        session.cf.templates["HostedRuntime"] = json.loads(json.dumps(PREVIOUS_RUNTIME))
        with self.assertRaisesRegex(ValueError, "^base_template_hostedruntime$"):
            deploy.plan(session, None, SOURCE, False)
        with self.assertRaisesRegex(ValueError, "^base_template_hostedruntime$"):
            deploy.update_api(session, None, "api", values(OLD), values(NEW), "DEPLOY-RUN-1-1")
        self.assertEqual(session.cf.requests, [])

    def test_stacks_on_the_p6_010_templates_are_refused(self) -> None:
        """SecurityFoundation and Application must run the branding cleanup templates."""
        for name in ("SecurityFoundation", "Application"):
            session = Session()
            previous = deploy.HERE.parent / "p6-010/release" / f"{name}.release.template.json"
            session.cf.templates[name] = json.loads(previous.read_bytes())
            with self.assertRaisesRegex(ValueError, f"^base_template_{name.lower()}$"):
                deploy.plan(session, None, SOURCE, False)


class SwitchPending(PreviousRuntime):
    """P6-010: while HostedRuntime runs the previous template, plans pass and API changes are
    refused before any change set (the operator applies the template with the Gen3 variable)."""

    def test_plan_reports_the_pending_switch(self) -> None:
        session = Session()
        session.cf.templates["HostedRuntime"] = json.loads(json.dumps(PREVIOUS_RUNTIME))
        planned = deploy.plan(session, None, SOURCE, False)
        self.assertEqual(planned["hostedRuntimeTemplate"], "previous_apply_with_operator_tool")

    def test_an_api_change_is_refused_until_the_switch(self) -> None:
        session = Session()
        session.ecr.digests.add(NEW)
        session.cf.templates["HostedRuntime"] = json.loads(json.dumps(PREVIOUS_RUNTIME))
        for kind, before, after in (("api", OLD, NEW), ("rollback", NEW, OLD)):
            with self.assertRaisesRegex(ValueError, "^hosted_runtime_switch_pending$"):
                deploy.update_api(
                    session, None, kind, values(before), values(after), "DEPLOY-RUN-1-1"
                )
        self.assertEqual(session.cf.requests, [])

    def test_after_the_switch_api_changes_reuse_the_template(self) -> None:
        session = Session()
        session.ecr.digests.add(NEW)
        result = deploy.update_api(session, None, "api", values(OLD), values(NEW), "DEPLOY-RUN-1-1")
        self.assertTrue(session.cf.requests[-1]["UsePreviousTemplate"])
        self.assertEqual(result["template"], "reused")


class TemplateRide(PreviousRuntime):
    """HostedRuntime's release template rides with the next API change when a release allows it
    (RIDE_WITH_API; P6-002 part 2 and P6-009 did). Exercised here with the P6-010 template over
    the P6-009 one."""

    def setUp(self) -> None:
        super().setUp()
        patcher = mock.patch.object(deploy, "RIDE_WITH_API", True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def on_previous(self) -> Session:
        session = Session()
        session.ecr.digests.add(NEW)
        session.cf.templates["HostedRuntime"] = json.loads(json.dumps(PREVIOUS_RUNTIME))
        return session

    def test_plan_accepts_the_previous_template(self) -> None:
        session = self.on_previous()
        planned = deploy.plan(session, None, SOURCE, False)
        self.assertEqual(planned["hostedRuntimeTemplate"], "previous_moves_with_next_api")
        self.assertEqual(
            deploy.plan(Session(), None, SOURCE, False)["hostedRuntimeTemplate"], "release"
        )

    def test_the_first_api_change_sends_the_reviewed_template(self) -> None:
        session = self.on_previous()
        result = deploy.update_api(session, None, "api", values(OLD), values(NEW), "DEPLOY-RUN-1-1")
        request = session.cf.requests[-1]
        self.assertNotIn("UsePreviousTemplate", request)
        self.assertEqual(
            request["TemplateBody"],
            (deploy.RELEASE / "HostedRuntime.release.template.json").read_text(),
        )
        self.assertEqual(result["template"], "release_applied")
        self.assertEqual(session.cf.templates["HostedRuntime"], RELEASE_RUNTIME)
        # Later changes reuse it (here: back to the old image).
        again = deploy.update_api(session, None, "api", values(NEW), values(OLD), "DEPLOY-RUN-1-1")
        self.assertTrue(session.cf.requests[-1]["UsePreviousTemplate"])
        self.assertNotIn("TemplateBody", session.cf.requests[-1])
        self.assertEqual(again["template"], "reused")

    def test_a_dormant_step_from_the_previous_template(self) -> None:
        session = self.on_previous()
        previous = deploy.base.api_service(session, None)["taskDefinition"]
        result = deploy.update_api(
            session, None, "api", values(OLD), values(NEW, "false", previous), "DEPLOY-RUN-1-1"
        )
        self.assertEqual(result["template"], "release_applied")
        self.assertIn("TemplateBody", session.cf.requests[-1])

    def test_a_rollback_after_the_dormant_step_keeps_the_release_template(self) -> None:
        session = self.on_previous()
        previous = deploy.base.api_service(session, None)["taskDefinition"]
        dormant = values(NEW, "false", previous)
        deploy.update_api(session, None, "api", values(OLD), dormant, "DEPLOY-RUN-1-1")
        # The migration failed: the parameters go back (Phase4PreviousApiTaskArn included).
        back = deploy.update_api(session, None, "rollback", dormant, values(OLD), "DEPLOY-RUN-1-1")
        self.assertTrue(session.cf.requests[-1]["UsePreviousTemplate"])
        self.assertEqual(back["template"], "reused")
        self.assertEqual(session.cf.templates["HostedRuntime"], RELEASE_RUNTIME)
        self.assertEqual(deploy.api_values(session.cf), values(OLD))

    def test_only_hosted_runtime_may_be_on_its_earlier_template(self) -> None:
        session = Session()
        session.cf.templates["Application"] = json.loads(
            (deploy.HERE / "release/Application.release.template.json").read_bytes()
        )
        session.cf.templates["Application"]["Resources"]["Extra"] = {"Type": "AWS::SQS::Queue"}
        with self.assertRaisesRegex(ValueError, "^base_template_application$"):
            deploy.plan(session, None, SOURCE, False)
        # An Application stack on any other template (here P6-002's) is refused: the
        # operator applies the release one before the pipeline deploys.
        binding = deploy.base.base_manifest()["stacks"]["Application"]
        real = deploy.base.live_digest
        older = json.loads((deploy.HERE / "release/release.json").read_bytes())
        self.assertNotEqual(
            older["stacks"]["Application"]["releaseSha256"], binding["releaseSha256"]
        )

        def digest(cf: Any, stack: str, *rest: Any) -> str:
            if stack == binding["id"] and not rest:
                return str(older["stacks"]["Application"]["releaseSha256"])
            return str(real(cf, stack, *rest))

        with mock.patch.object(deploy.base, "live_digest", digest):
            with self.assertRaisesRegex(ValueError, "^base_template_application$"):
                deploy.plan(Session(), None, SOURCE, False)

    def test_the_release_template_changes_only_the_allowed_origin(self) -> None:
        def environment(template: dict[str, Any]) -> list[Any]:
            task = template["Resources"]["ApiTask"]["Properties"]
            return list(task["ContainerDefinitions"][0]["Environment"])

        added = [e for e in environment(RELEASE_RUNTIME) if e not in environment(PREVIOUS_RUNTIME)]
        self.assertEqual(
            added, [{"Name": "MARATHON_ALLOWED_ORIGIN", "Value": "https://fotosho.co"}]
        )
        self.assertEqual(len(environment(RELEASE_RUNTIME)), len(environment(PREVIOUS_RUNTIME)))
        self.assertEqual(RELEASE_RUNTIME["Parameters"], PREVIOUS_RUNTIME["Parameters"])

    def test_the_template_is_read_back_after_the_update(self) -> None:
        session = self.on_previous()
        execute = session.cf.execute_change_set

        def stays_old(StackName: str, ChangeSetName: str) -> None:
            execute(StackName, ChangeSetName)
            session.cf.templates["HostedRuntime"] = json.loads(json.dumps(PREVIOUS_RUNTIME))

        session.cf.execute_change_set = stays_old  # type: ignore[method-assign]
        with self.assertRaisesRegex(ValueError, "^template_readback$"):
            deploy.update_api(session, None, "api", values(OLD), values(NEW), "DEPLOY-RUN-1-1")

    def test_other_templates_are_refused(self) -> None:
        session = self.on_previous()
        session.cf.templates["HostedRuntime"]["Resources"]["Extra"] = {"Type": "AWS::SQS::Queue"}
        with self.assertRaisesRegex(ValueError, "^base_template_hostedruntime$"):
            deploy.plan(session, None, SOURCE, False)
        with self.assertRaisesRegex(ValueError, "^base_template_hostedruntime$"):
            deploy.update_api(session, None, "api", values(OLD), values(NEW), "DEPLOY-RUN-1-1")
        self.assertEqual(session.cf.requests, [])
        # A change set proposing anything but the reviewed template is refused and deleted.
        session = self.on_previous()
        session.cf.change_template = PREVIOUS_RUNTIME
        with self.assertRaisesRegex(ValueError, "^change_set_template$"):
            deploy.update_api(session, None, "api", values(OLD), values(NEW), "DEPLOY-RUN-1-1")
        self.assertEqual(session.cf.executed, [])
        self.assertEqual(len(session.deleted), 1)


class UpdateImage(Base):
    def published(self) -> Session:
        session = Session()
        session.ecr.digests.add(NEW)
        return session

    def test_moves_only_the_image_with_a_deploy_change_set(self) -> None:
        session = self.published()
        state: dict[str, Any] = {}
        result = deploy.update_api(
            session, None, "api", values(OLD), values(NEW), "DEPLOY-RUN-123-1", state
        )
        request = session.cf.requests[-1]
        self.assertRegex(request["ChangeSetName"], r"^deploy-api-[0-9a-f]{8}$")
        self.assertTrue(request["UsePreviousTemplate"])
        self.assertEqual(request["RoleARN"], fakes.BASE["stacks"]["HostedRuntime"]["roleArn"])
        changed = [p for p in request["Parameters"] if not p.get("UsePreviousValue")]
        self.assertEqual(changed, [{"ParameterKey": "Phase4ApiImageDigest", "ParameterValue": NEW}])
        self.assertEqual(result["imageDigest"], NEW)
        self.assertEqual(session.ecs.image, NEW)
        self.assertTrue(state["apiExecuted"])

    def refused(self, session: Session, label: str, kind: str = "api") -> None:
        state: dict[str, Any] = {}
        with self.assertRaisesRegex(ValueError, f"^{label}$"):
            deploy.update_api(session, None, kind, values(OLD), values(NEW), "R", state)
        self.assertEqual(session.cf.executed, [])
        self.assertNotIn("apiExecuted", state)

    def test_refused_change_sets_are_deleted_and_move_nothing(self) -> None:
        session = self.published()
        session.extra_entries["ApiRole"] = ("Modify", "False")
        self.refused(session, "change_set_not_as_expected")
        self.assertEqual(len(session.deleted), 1)
        session = self.published()
        session.cf.change_template = {"Resources": {}}
        self.refused(session, "change_set_template")
        session = self.published()
        session.cf.change_parameter_override = {"Phase4ApiImageDigest": OLD}
        self.refused(session, "change_set_api_parameter")
        session = self.published()
        session.cf.change_status = "FAILED"
        self.refused(session, "change_set_failed")
        session = self.published()
        session.cf.execution_status = "UNAVAILABLE"
        self.refused(session, "change_set_not_executable")
        session = self.published()
        session.cf.change_drop_parameter = "Phase4ActivateApi"
        self.refused(session, "change_set_parameters")

    def test_parameter_drift_in_the_change_set_is_refused(self) -> None:
        session = self.published()
        key = next(
            k
            for k, v in session.cf.definitions.items()
            if not v.get("NoEcho") and k not in {"Phase4ApiImageDigest", "Phase4ActivateApi"}
        )
        session.cf.change_parameter_override = {key: "changed"}
        self.refused(session, "change_set_parameter_value")

    def test_preconditions(self) -> None:
        session = self.published()
        with self.assertRaisesRegex(ValueError, "^api_not_on_source$"):
            deploy.update_api(session, None, "api", values(NEW), values(OLD), "R")
        self.refused(Session(), "target_image_not_in_registry")
        session = self.published()
        session.cf.values["Phase4ActivateApi"] = "false"
        self.refused(session, "api_not_on_source")
        with self.assertRaisesRegex(ValueError, "^change_kind$"):
            deploy.update_api(self.published(), None, "other", values(OLD), values(NEW), "R")

    def test_a_crashing_api_still_rolls_back(self) -> None:
        session = self.published()
        session.ecs.running = 0  # not steady
        self.refused(session, "api_not_steady")

        def recover(image: str) -> None:
            session.ecs.move_to(image)
            session.ecs.running = 1

        session.cf.on_execute = lambda image: recover(image)
        state: dict[str, Any] = {}
        deploy.update_api(session, None, "rollback", values(OLD), values(NEW), "R", state)
        self.assertRegex(session.cf.executed[-1], r"^deploy-rollback-[0-9a-f]{8}$")

    def test_failed_stack_update_is_reported(self) -> None:
        session = self.published()

        def fail(image: str) -> None:
            session.cf.status = "UPDATE_ROLLBACK_COMPLETE"

        session.cf.on_execute = fail
        with self.assertRaisesRegex(ValueError, "^stack_update_failed$"):
            deploy.update_api(session, None, "api", values(OLD), values(NEW), "R")


class Run(Base):
    def go(self, session: Session) -> dict[str, Any]:
        with mock.patch.object(deploy, "publish_image", lambda *a: NEW):
            session.ecr.digests.add(NEW)
            out = io.StringIO()
            with redirect_stdout(out):
                try:
                    return deploy.run(
                        session,
                        None,
                        SOURCE,
                        Path("a"),
                        Path("w"),
                        False,
                        worker_artifacts_dir=Path("k"),
                    )
                except SystemExit as stop:
                    self.assertEqual(stop.code, 1)
                    result: dict[str, Any] = json.loads(out.getvalue())
                    return result

    def test_deploys_api_then_web(self) -> None:
        session = Session()
        result = self.go(session)
        self.assertTrue(result["completed"])
        self.assertEqual(session.ecs.image, NEW)
        self.assertEqual(self.web.route, WEB_NEW)
        self.assertEqual(result["previousWebDeployment"], WEB_OLD)
        # After the API only the API endpoints count; a broken website cannot block a fix.
        self.assertEqual(self.health_urls[0], deploy.API_HEALTH)
        self.assertEqual(self.health_urls[1], deploy.HEALTH)

    def test_unchanged_api_deploys_only_the_web(self) -> None:
        self.git.api = False
        session = Session()
        result = self.go(session)
        self.assertTrue(result["completed"])
        self.assertEqual(session.cf.executed, [])
        self.assertEqual(self.web.route, WEB_NEW)

    def test_failed_health_after_web_rolls_both_back(self) -> None:
        self.health = [True, False]
        session = Session()
        result = self.go(session)
        self.assertEqual(result["failed"], "health_failed_after_web")
        self.assertEqual(result["rolledBack"]["web"], "restored")
        self.assertEqual(result["rolledBack"]["api"], "restored")
        self.assertEqual(self.web.route, WEB_OLD)
        self.assertEqual(session.ecs.image, OLD)
        self.assertRegex(session.cf.executed[-1], r"^deploy-rollback-[0-9a-f]{8}$")

    def test_failed_health_after_api_rolls_back_the_api_only(self) -> None:
        self.health = [False]
        session = Session()
        result = self.go(session)
        self.assertEqual(result["failed"], "health_failed_after_api")
        self.assertNotIn("web", result["rolledBack"])
        self.assertEqual(self.web.published, [])
        self.assertEqual(session.ecs.image, OLD)

    def test_failed_web_publish_restores_the_api_and_leaves_the_alias(self) -> None:
        self.web.publish_fails = True
        session = Session()
        result = self.go(session)
        self.assertEqual(result["failed"], "web_deployment_failed")
        self.assertEqual(self.web.routed, [])
        self.assertNotIn("web", result["rolledBack"])
        self.assertEqual(session.ecs.image, OLD)

    def test_web_rollback_waits_for_a_late_deployment_before_routing_back(self) -> None:
        # The new deployment is still running when health fails; Amplify would route the
        # alias to it when it finishes, so the rollback waits for it first.
        self.health = [True, False]
        self.web.route = WEB_OLD

        def publish(session: Any, artifacts: Path, source_sha: str, state: Any) -> str:
            state["webDeployment"] = WEB_NEW
            self.web.statuses = ["IN_PROGRESS", "IN_PROGRESS", "SUCCEEDED"]
            return WEB_NEW

        with mock.patch.object(deploy, "publish_web", publish):
            result = self.go(Session())
        self.assertEqual(result["rolledBack"]["web"], "restored")
        self.assertEqual(self.web.statuses, [])
        self.assertEqual(self.web.route, WEB_OLD)

    def test_refused_api_change_reports_nothing_moved(self) -> None:
        session = Session()
        session.extra_entries["ApiRole"] = ("Modify", "False")
        result = self.go(session)
        self.assertEqual(result["failed"], "change_set_not_as_expected")
        self.assertNotIn("api", result["rolledBack"])
        self.assertEqual(session.cf.executed, [])

    def test_too_little_session_time_changes_nothing(self) -> None:
        session = Session()
        with mock.patch.dict(deploy.os.environ, {"DEPLOY_CREDENTIALS_EXPIRE": expires_in(1800)}):
            result = self.go(session)
        self.assertEqual(result["failed"], "too_little_session_time_for_api")
        self.assertEqual(session.cf.executed, [])
        self.assertEqual(self.web.published, [])

    def test_a_failed_plan_changes_nothing(self) -> None:
        self.git.main.discard(SOURCE)
        session = Session()
        with self.assertRaisesRegex(ValueError, "^source_not_on_main$"):
            deploy.run(
                session, None, SOURCE, Path("a"), Path("w"), False, worker_artifacts_dir=Path("k")
            )
        self.assertEqual(session.cf.executed, [])
        self.assertEqual(self.web.published, [])


class Migration(Base):
    def setUp(self) -> None:
        super().setUp()
        self.git.migrations = True
        self.session = Session()
        self.session.task_line = {
            "pipelineMigrationCompleted": True,
            "imageDigest": NEW,
            "fromRevision": "0029",
            "toRevision": "0030",
            "applied": ["0030"],
            **EVIDENCE,
        }
        self.seen: list[dict[str, Any]] = []

        def during() -> None:
            # The migration runs while the service still runs the old image.
            self.seen.append(
                {
                    "service": self.session.ecs.image,
                    "active": self.session.cf.values[deploy.ACTIVATE],
                    "task": self.session.executions[-1]["taskDefinition"],
                }
            )

        self.session.on_migrate = during

    def go(self) -> dict[str, Any]:
        return Run.go(self, self.session)  # type: ignore[arg-type]

    def test_registers_dormant_migrates_then_activates(self) -> None:
        result = self.go()
        self.assertTrue(result["completed"], result)
        self.assertEqual(self.seen, [{"service": OLD, "active": "false", "task": f"{FAMILY}:16"}])
        self.assertEqual(self.session.executions, [{"taskDefinition": f"{FAMILY}:16"}])
        self.assertEqual(self.session.ecs.image, NEW)
        self.assertEqual(self.session.cf.values[deploy.ACTIVATE], "true")
        self.assertEqual(self.session.cf.values[deploy.PREVIOUS], f"{FAMILY}:6")
        self.assertEqual(len(self.session.cf.executed), 2)
        for name in self.session.cf.executed:
            self.assertRegex(name, r"^deploy-api-[0-9a-f]{8}$")
        dormant, active = (
            [p for p in r["Parameters"] if not p.get("UsePreviousValue")]
            for r in self.session.cf.requests
        )
        self.assertEqual(sorted(p["ParameterKey"] for p in dormant), sorted(deploy.API_KEYS))
        self.assertEqual(active, [{"ParameterKey": deploy.ACTIVATE, "ParameterValue": "true"}])
        self.assertEqual(result["api"]["migration"]["applied"], ["0030"])
        self.assertEqual(self.web.route, WEB_NEW)

    def test_a_busy_processing_queue_changes_nothing(self) -> None:
        self.session.queue["ApproximateNumberOfMessagesNotVisible"] = "2"
        result = self.go()
        self.assertEqual(result["failed"], "processing_not_quiet_retry_later")
        self.assertEqual(self.session.cf.executed, [])
        self.assertEqual(self.session.executions, [])
        self.assertNotIn("api", result["rolledBack"])

    def test_too_little_time_for_the_migration_changes_nothing(self) -> None:
        with mock.patch.dict(deploy.os.environ, {"DEPLOY_CREDENTIALS_EXPIRE": expires_in(5000)}):
            result = self.go()
        self.assertEqual(result["failed"], "too_little_session_time_for_migration")
        self.assertEqual(self.session.cf.executed, [])
        self.assertEqual(self.session.executions, [])

    def test_failed_migration_restores_the_api_parameters(self) -> None:
        self.session.execution_status = "FAILED"
        self.session.task_line = {
            "pipelineMigrationCompleted": False,
            "label": "migration_stopped_inspect_without_retry",
            **{**EVIDENCE, "migration_committed": False},
        }
        result = self.go()
        self.assertEqual(result["failed"], "migration_failed_inspect_without_retry")
        self.assertEqual(result["rolledBack"]["api"], "restored")
        self.assertEqual(result["rolledBack"]["database"], "check_migration")
        self.assertEqual(self.session.ecs.image, OLD)
        self.assertEqual({k: self.session.cf.values[k] for k in deploy.API_KEYS}, values(OLD))
        self.assertRegex(self.session.cf.executed[-1], r"^deploy-rollback-[0-9a-f]{8}$")
        self.assertEqual(self.web.published, [])

    def test_a_committed_migration_stays_when_the_api_rolls_back(self) -> None:
        self.health = [False]
        result = self.go()
        self.assertEqual(result["failed"], "health_failed_after_api")
        self.assertEqual(result["rolledBack"]["api"], "restored")
        self.assertEqual(result["rolledBack"]["database"], "migrated_forward")
        self.assertEqual(self.session.ecs.image, OLD)
        self.assertEqual(result["migration"]["applied"], ["0030"])

    def test_a_rerun_after_the_database_moved_needs_a_human_check(self) -> None:
        line = {
            "pipelineMigrationCompleted": True,
            "imageDigest": NEW,
            "fromRevision": "0030",
            "toRevision": "0030",
            "applied": [],
        }
        self.session.task_line = dict(line)
        result = self.go()
        self.assertEqual(
            result["failed"], "database_already_at_head_check_then_rerun_with_migration_checked"
        )
        self.assertEqual(self.session.ecs.image, OLD)
        # After reading the earlier run's result line, the confirmed re-run activates.
        self.setUp()
        self.session.task_line = dict(line)
        with mock.patch.object(deploy, "publish_image", lambda *a: NEW):
            self.session.ecr.digests.add(NEW)
            with redirect_stdout(io.StringIO()):
                done = deploy.run(
                    self.session, None, SOURCE, Path("a"), Path("w"), False, True, Path("k")
                )
        self.assertTrue(done["completed"])
        self.assertTrue(done["migrationChecked"])
        self.assertFalse(result["migrationChecked"])
        self.assertEqual(self.session.ecs.image, NEW)

    def test_earlier_specd_revisions_applied_first_are_accepted(self) -> None:
        assert self.session.task_line is not None
        self.session.task_line.update(applied=["0029", "0030"], fromRevision="0028")
        self.assertTrue(self.go()["completed"])

    def test_a_result_that_does_not_match_is_refused(self) -> None:
        for change in (
            {"imageDigest": OLD},
            {"applied": ["0031"]},
            {"toRevision": "0031"},
            {"catalog_verified": False},
            {"pipelineMigrationCompleted": False},
        ):
            self.setUp()
            assert self.session.task_line is not None
            self.session.task_line.update(change)
            result = self.go()
            self.assertEqual(result["failed"], "migration_failed_inspect_without_retry", change)
            self.assertEqual(self.session.ecs.image, OLD)

    def test_an_unfinished_migration_is_left_running_for_a_human(self) -> None:
        self.session.execution_status = "RUNNING"
        with mock.patch.object(deploy, "MIGRATION_WAIT", -1):
            result = self.go()
        self.assertEqual(result["failed"], "migration_still_running_inspect_without_retry")
        self.assertEqual(result["rolledBack"]["database"], "check_migration")
        self.assertEqual(self.session.ecs.image, OLD)

    def test_no_task_in_the_result(self) -> None:
        for answer, label in (
            (
                {"status": "FAILED", "error": "task_definition_not_api_family"},
                "migration_task_not_started",
            ),
            (
                {"status": "TIMED_OUT", "error": "States.Timeout", "cause": "not json"},
                "migration_task_unknown_inspect_without_retry",
            ),
        ):
            self.setUp()
            self.session.describe_execution = lambda executionArn, a=answer: a  # type: ignore[method-assign]
            result = self.go()
            self.assertEqual(result["failed"], label)
            self.assertEqual(result["rolledBack"]["database"], "check_migration")
            self.assertEqual(self.session.ecs.image, OLD)

    def test_a_failed_execution_is_refused_even_with_a_good_line(self) -> None:
        self.session.execution_status = "FAILED"
        result = self.go()
        self.assertEqual(result["failed"], "migration_failed_inspect_without_retry")
        self.assertEqual(result["rolledBack"]["database"], "migrated_forward")

    def test_the_registered_task_must_run_the_new_image(self) -> None:
        real = self.session.describe_task_definition

        def other(taskDefinition: str) -> dict[str, Any]:
            answer = real(taskDefinition)
            if self.session.registered and taskDefinition.endswith(f":{self.session.registered}"):
                answer["taskDefinition"]["containerDefinitions"][0]["image"] = "x@" + OLD
            return answer

        self.session.ecs.describe_task_definition = other  # type: ignore[method-assign]
        result = self.go()
        self.assertEqual(result["failed"], "api_task_definition_binding")
        self.assertEqual(self.session.executions, [])
        self.assertEqual(self.session.ecs.image, OLD)

    def test_dormant_change_set_may_not_move_the_service_or_more(self) -> None:
        self.session.extra_entries["ApiService"] = ("Modify", "True")
        result = self.go()
        self.assertEqual(result["failed"], "change_set_not_as_expected")
        self.assertEqual(self.session.cf.executed, [])
        self.assertEqual(self.session.executions, [])


class MigrationPlan(unittest.TestCase):
    """migration_plan against a real temporary git repository and the real alembic graph."""

    def setUp(self) -> None:
        import shutil
        import subprocess
        import tempfile

        (deploy.ROOT / "infra/.tools").mkdir(exist_ok=True)
        self.root = Path(tempfile.mkdtemp(dir=deploy.ROOT / "infra/.tools"))
        self.addCleanup(shutil.rmtree, self.root)
        shutil.copy(deploy.ROOT / "alembic.ini", self.root / "alembic.ini")
        shutil.copytree(
            deploy.ROOT / "db/migrations",
            self.root / "db/migrations",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        (self.root / "scripts/stage3").mkdir(parents=True)
        shutil.copy(
            deploy.ROOT / "scripts/stage3/pipeline_migration.py", self.root / "scripts/stage3"
        )

        def run(*args: str) -> str:
            return subprocess.run(
                ["git", *args], cwd=self.root, check=True, capture_output=True, text=True
            ).stdout.strip()

        self.run = run
        (self.root / ".gitignore").write_text("__pycache__/\n")
        run("init", "-q")
        run(
            "-c",
            "user.email=t@example.invalid",
            "-c",
            "user.name=t",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "empty",
        )
        run("add", "-A")
        run("-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-q", "-m", "a")
        self.live = run("rev-parse", "HEAD")
        self.head = deploy.migration_module().scripts(self.root).get_heads()[0]
        patch = mock.patch.object(deploy, "ROOT", self.root)
        patch.start()
        self.addCleanup(patch.stop)

    def add(self, revision: str, spec: dict[str, Any] | None, *, sql: bool = True) -> str:
        versions = self.root / "db/migrations/versions"
        (versions / f"{revision}_example.py").write_text(
            f'revision = "{revision}"\ndown_revision = "{self.head}"\n'
            "branch_labels = None\ndepends_on = None\n\n\n"
            "def upgrade() -> None:\n    pass\n\n\ndef downgrade() -> None:\n    pass\n"
        )
        if sql:
            (self.root / f"db/migrations/{revision}_example.sql").write_text("SELECT 1;\n")
        if spec is not None:
            (self.root / "db/migrations/specs").mkdir(exist_ok=True)
            (self.root / f"db/migrations/specs/{revision}.json").write_text(json.dumps(spec))
        self.run("add", "-A")
        self.run(
            "-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-q", "-m", "b"
        )
        return str(self.run("rev-parse", "HEAD"))

    @staticmethod
    def spec(revision: str, **extra: Any) -> dict[str, Any]:
        return {
            "revision": revision,
            "newRoles": [],
            "definers": [],
            "newTables": [],
            "definerFunctions": {},
            **extra,
        }

    def test_an_added_migration_with_its_spec(self) -> None:
        source = self.add("0090", self.spec("0090", newTables=["example_rows"]))
        self.assertEqual(deploy.migration_plan(self.live, source), ["0090"])
        self.assertEqual(deploy.migration_plan(source, source), [])

    def test_a_missing_or_invalid_spec_is_refused(self) -> None:
        source = self.add("0090", None)
        with self.assertRaisesRegex(ValueError, "^migration_spec_missing$"):
            deploy.migration_plan(self.live, source)

    def test_an_invalid_spec_is_refused(self) -> None:
        source = self.add("0090", self.spec("0090", newRoles=["Robert'); DROP"]))
        with self.assertRaisesRegex(ValueError, "^migration_spec_roles$"):
            deploy.migration_plan(self.live, source)

    def test_a_changed_existing_migration_is_refused(self) -> None:
        path = next((self.root / "db/migrations").glob("0029_*.sql"))
        path.write_text(path.read_text() + "\n-- changed\n")
        source = self.add("0090", self.spec("0090"))
        with self.assertRaisesRegex(ValueError, "^existing_migration_changed$"):
            deploy.migration_plan(self.live, source)

    def test_a_spec_without_its_module_is_refused(self) -> None:
        (self.root / "db/migrations/specs").mkdir(exist_ok=True)
        (self.root / "db/migrations/specs/0091.json").write_text(json.dumps(self.spec("0091")))
        source = self.add("0090", self.spec("0090"))
        with self.assertRaisesRegex(ValueError, "^migration_spec_missing$"):
            deploy.migration_plan(self.live, source)

    def test_specs_are_read_from_the_deployed_commit_only(self) -> None:
        source = self.add("0090", self.spec("0090"))
        self.run("checkout", "-q", self.live)
        with self.assertRaisesRegex(ValueError, "^migrations_deploy_from_the_newest_main_only$"):
            deploy.migration_plan(self.live, source)

    def test_only_migration_files(self) -> None:
        (self.root / "db/migrations/README").write_text("x")
        source = self.add("0090", self.spec("0090"))
        with self.assertRaisesRegex(ValueError, "^migration_path$"):
            deploy.migration_plan(self.live, source)


class WebChecks(Base):
    def test_wait_web_requires_a_prebuilt_artifact(self) -> None:
        self.web.source_type = "REPOSITORY"
        with self.assertRaisesRegex(ValueError, "^web_source_type$"):
            deploy.wait_web(None, WEB_NEW)
        self.web.source_type = "PREBUILT_ARTIFACT"
        self.web.statuses = ["FAILED"]
        with self.assertRaisesRegex(ValueError, "^web_deployment_failed$"):
            deploy.wait_web(None, WEB_NEW)

    def test_publish_verifies_the_sealed_build(self) -> None:
        verify = mock.Mock(side_effect=ValueError("frontend_manifest_binding"))
        with (
            mock.patch.object(deploy.frontend_release, "verify", verify),
            self.assertRaisesRegex(ValueError, "^frontend_manifest_binding$"),
        ):
            REAL_PUBLISH_WEB(None, Path("w"), SOURCE, {})


class Guards(unittest.TestCase):
    def test_only_the_github_deploy_role(self) -> None:
        ok = "arn:aws:sts::089296488629:assumed-role/MarathonPhotoDev-GitHubDeploy/deploy-1-1"
        self.assertTrue(deploy.ROLE_SESSION.fullmatch(ok))
        for arn in (
            "arn:aws:iam::089296488629:user/nabila-admin",
            "arn:aws:sts::089296488629:assumed-role/MarathonPhotoDevDeploymentOperator/x",
            "arn:aws:sts::111111111111:assumed-role/MarathonPhotoDev-GitHubDeploy/x",
        ):
            self.assertIsNone(deploy.ROLE_SESSION.fullmatch(arn), arn)

    def test_aws_binds_account_and_role(self) -> None:
        for identity, label in (
            ({"Account": "111111111111", "Arn": "x"}, "account_binding"),
            (
                {"Account": "089296488629", "Arn": "arn:aws:iam::089296488629:user/a"},
                "github_deploy_role_required",
            ),
        ):
            sts = mock.Mock()
            sts.client.return_value.get_caller_identity.return_value = identity
            with (
                mock.patch("boto3.Session", return_value=sts),
                self.assertRaisesRegex(ValueError, f"^{label}$"),
            ):
                deploy.aws()

    def test_publish_image_verifies_the_seal(self) -> None:
        with (
            mock.patch.object(
                deploy.api_artifacts, "verify", side_effect=ValueError("api_manifest_binding")
            ),
            self.assertRaisesRegex(ValueError, "^api_manifest_binding$"),
        ):
            deploy.publish_image(Session(), None, Path("a"), SOURCE)

    def test_run_reference_needs_numeric_run_ids(self) -> None:
        with mock.patch.dict(deploy.os.environ, {"GITHUB_RUN_ID": "12", "GITHUB_RUN_ATTEMPT": "x"}):
            with self.assertRaisesRegex(ValueError, "^run_id$"):
                deploy.run_reference()

    def test_session_expiry_is_required(self) -> None:
        with mock.patch.dict(deploy.os.environ, {"DEPLOY_CREDENTIALS_EXPIRE": ""}):
            with self.assertRaisesRegex(ValueError, "^credential_expiry_unknown$"):
                deploy.seconds_left()

    def test_labels_never_carry_messages(self) -> None:
        self.assertEqual(deploy.label(ValueError("fixed_label")), "fixed_label")
        self.assertEqual(deploy.label(ValueError("has a secret value")), "ValueError")
        self.assertEqual(deploy.label(RuntimeError("x")), "RuntimeError")
        error = Exception("message")
        error.response = {"Error": {"Code": "AccessDenied", "Message": "arn..."}}  # type: ignore[attr-defined]
        self.assertEqual(deploy.label(error), "aws:AccessDenied")

    def test_api_inputs_cover_migrations(self) -> None:
        for path in deploy.MIGRATION_INPUTS:
            self.assertIn(path, deploy.API_INPUTS)

    def test_budgets_fit_the_two_hour_session(self) -> None:
        # The worst case after each step starts, including a full rollback, fits the budget.
        api_worst = 2 * deploy.CHANGE_SET_WAIT + 2 * deploy.STACK_WAIT + deploy.HEALTH_WAIT
        web_worst = (
            2 * deploy.WEB_WAIT
            + 4 * deploy.CHANGE_SET_WAIT
            + deploy.HEALTH_WAIT
            + deploy.STACK_WAIT
        )
        self.assertGreaterEqual(deploy.BEFORE_API, api_worst)
        self.assertGreaterEqual(deploy.BEFORE_WEB, web_worst)
        # Both fit in the 7200 s session after the job's setup steps.
        self.assertLess(max(deploy.BEFORE_API, deploy.BEFORE_WEB), 7200 - 900)
        # With a migration: dormant step, migration, activation, health and a rollback.
        migration_worst = (
            3 * (deploy.CHANGE_SET_WAIT + deploy.STACK_WAIT)
            + deploy.MIGRATION_WAIT
            + deploy.HEALTH_WAIT
        )
        self.assertGreaterEqual(deploy.BEFORE_MIGRATION_API, migration_worst)
        self.assertLess(deploy.BEFORE_MIGRATION_API, 7200 - 600)
        self.assertGreater(deploy.MIGRATION_WAIT, 1200)  # the starter's own task limit
        self.assertGreaterEqual(deploy.HEALTH_WAIT, 6 * 3 * 20 + 5 * 15 - 60)


if __name__ == "__main__":
    unittest.main()


class RunWorker(Base):
    """run() with the worker: it moves after the API and before the website, only when the
    sealed package differs, never while Processing is off its reviewed template, and it is
    rolled back with the rest."""

    def go(self, session: Session) -> dict[str, Any]:
        return Run.go(self, session)  # type: ignore[arg-type]

    def test_an_unchanged_worker_is_uploaded_checked_and_left_alone(self) -> None:
        result = self.go(Session())
        self.assertTrue(result["completed"])
        self.assertEqual(self.worker.moves, [])
        self.assertEqual(self.worker.verified, [SOURCE])
        self.assertEqual(self.worker.uploaded, [KEY_OLD])
        self.assertNotIn("worker", result)
        self.assertEqual(result["previousWorkerPackageKey"], KEY_OLD)

    def test_a_changed_worker_moves_after_the_api_and_before_the_website(self) -> None:
        self.worker.package = KEY_NEW
        session = Session()
        order: list[str] = []
        real_update, real_publish = self.worker.update, self.web.publish

        def update(*args: Any, **kwargs: Any) -> dict[str, Any]:
            order.append("worker:" + session.ecs.image + ":" + self.web.route)
            return real_update(*args, **kwargs)

        def publish(*args: Any, **kwargs: Any) -> str:
            order.append("web:" + self.worker.live)
            return real_publish(*args, **kwargs)

        with (
            mock.patch.object(deploy, "update_worker", update),
            mock.patch.object(deploy, "publish_web", publish),
        ):
            result = self.go(session)
        self.assertTrue(result["completed"])
        self.assertEqual(order, [f"worker:{NEW}:{WEB_OLD}", f"web:{KEY_NEW}"])
        self.assertEqual(self.worker.moves, [(KEY_OLD, KEY_NEW)])
        self.assertEqual(result["worker"]["packageKey"], KEY_NEW)
        self.assertEqual(self.health_urls[1], deploy.API_HEALTH)  # after the worker

    def test_an_api_unchanged_commit_still_brings_the_worker_up_to_date(self) -> None:
        self.git.api = False
        self.worker.package = KEY_NEW
        result = self.go(Session())
        self.assertTrue(result["completed"])
        self.assertEqual(self.worker.live, KEY_NEW)

    def test_a_worker_change_off_the_reviewed_template_refuses_the_whole_run(self) -> None:
        self.worker.package, self.worker.current = KEY_NEW, False
        session = Session()
        with self.assertRaises(ValueError) as refused:
            self.go(session)
        self.assertEqual(str(refused.exception), "processing_release_pending_use_attended_release")
        self.assertEqual((session.ecs.image, self.web.route, self.worker.moves), (OLD, WEB_OLD, []))
        self.assertEqual(session.cf.executed, [])
        self.assertEqual(self.worker.uploaded, [])  # refused before the upload too

    def test_an_unchanged_worker_does_not_need_the_template(self) -> None:
        self.worker.current = False
        self.assertTrue(self.go(Session())["completed"])

    def test_failed_health_after_web_rolls_back_web_worker_and_api(self) -> None:
        self.worker.package = KEY_NEW
        self.health = [True, True, False]
        session = Session()
        result = self.go(session)
        self.assertEqual(result["failed"], "health_failed_after_web")
        self.assertEqual(
            result["rolledBack"],
            {"web": "restored", "worker": "restored", "api": "restored", "healthy": True},
        )
        self.assertEqual(self.worker.moves, [(KEY_OLD, KEY_NEW), (KEY_NEW, KEY_OLD)])
        self.assertEqual((session.ecs.image, self.web.route), (OLD, WEB_OLD))

    def test_a_failed_worker_readback_restores_the_worker_and_the_api(self) -> None:
        self.worker.package, self.worker.fail_after_move = KEY_NEW, True
        session = Session()
        result = self.go(session)
        self.assertEqual(result["failed"], "worker_code_readback")
        self.assertEqual(result["rolledBack"]["worker"], "restored")
        self.assertEqual(result["rolledBack"]["api"], "restored")
        self.assertNotIn("web", result["rolledBack"])
        self.assertEqual((self.worker.live, session.ecs.image), (KEY_OLD, OLD))
        self.assertEqual(self.web.published, [])

    def test_failed_health_after_the_api_never_moves_the_worker(self) -> None:
        self.worker.package = KEY_NEW
        self.health = [False]
        result = self.go(Session())
        self.assertEqual(result["failed"], "health_failed_after_api")
        self.assertEqual(self.worker.moves, [])
        self.assertNotIn("worker", result["rolledBack"])

    def test_too_little_time_for_the_worker_restores_the_api(self) -> None:
        self.worker.package = KEY_NEW
        session = Session()
        real = deploy.require_time

        def require_time(seconds: int, label: str) -> None:
            if label == "too_little_session_time_for_worker":
                raise ValueError(label)
            real(seconds, label)

        with mock.patch.object(deploy, "require_time", require_time):
            result = self.go(session)
        self.assertEqual(result["failed"], "too_little_session_time_for_worker")
        self.assertEqual((self.worker.moves, session.ecs.image), ([], OLD))

    def test_the_website_step_reserves_time_for_the_worker_rollback(self) -> None:
        self.worker.package = KEY_NEW
        seen: dict[str, int] = {}

        def require_time(seconds: int, label: str) -> None:
            seen[label] = seconds

        with mock.patch.object(deploy, "require_time", require_time):
            self.assertTrue(self.go(Session())["completed"])
        self.assertEqual(
            seen["too_little_session_time_for_web"], deploy.BEFORE_WEB + deploy.WORKER_MOVE
        )
        self.assertEqual(seen["too_little_session_time_for_worker"], deploy.BEFORE_WORKER)

    def test_the_worker_budget_covers_the_move_health_and_every_rollback(self) -> None:
        # Move, API health, waiting out a running update, the worker rollback, the API
        # rollback and the closing health check, plus margin.
        self.assertEqual(
            deploy.BEFORE_WORKER,
            deploy.WORKER_MOVE
            + deploy.HEALTH_WAIT
            + deploy.WORKER_STACK_WAIT
            + deploy.FUNCTION_WAIT
            + deploy.WORKER_MOVE
            + deploy.API_MOVE
            + deploy.FINAL_HEALTH
            + 300,
        )
        self.assertLess(deploy.BEFORE_WORKER, 7200)

    def test_worker_artifacts_are_required(self) -> None:
        with self.assertRaises(ValueError) as refused:
            deploy.run(Session(), None, SOURCE, Path("a"), Path("w"), False)
        self.assertEqual(str(refused.exception), "worker_artifacts_required")


# --- the worker steps themselves, against a fake Processing stack, S3 and Lambda ---------------

PROCESSING_TEMPLATE = json.loads(deploy.processing_template())
FUNCTIONS = deploy.WORKER["functions"]
DEPENDENTS = deploy.WORKER["dependents"]


class Processing:
    """CloudFormation for MarathonPhotoDevProcessing: change sets list what CloudFormation
    listed on 15 Dec 2026 for a key-only change (describe-change-set with property values:
    both functions' Code.S3Key, the schedule and its permission re-evaluated dynamically)."""

    def __init__(self) -> None:
        self.values = {k: f"value-{k}" for k in PROCESSING_TEMPLATE["Parameters"]}
        self.values[deploy.WORKER_KEY] = KEY_OLD
        self.stack_id = deploy.WORKER["stackId"]
        self.statuses: list[str] = []  # describe_stacks answers before `status`
        self.status = "UPDATE_COMPLETE"
        self.template: dict[str, Any] = PROCESSING_TEMPLATE
        self.template_after_execute: dict[str, Any] | None = None
        self.change_template: dict[str, Any] | None = None
        self.requests: list[dict[str, Any]] = []
        self.describes: list[dict[str, Any]] = []
        self.executed: list[str] = []
        self.deleted: list[str] = []
        self.extra: dict[str, Any] = {}
        self.function_details = [
            {"Target": {"Path": "/Properties/Code/S3Key"}, "Evaluation": "Static"},
            {"Target": {"Path": "/Properties/Code/S3Key"}, "Evaluation": "Dynamic"},
        ]
        self.dependent_details = [{"Evaluation": "Dynamic", "Target": {"Attribute": "Properties"}}]
        self.dependent_replacement = "Conditional"
        self.parameter_override: dict[str, str] = {}
        self.fail_update = False
        self.ignore_parameters = False
        self.codes = {KEY_OLD: CODE_OLD, KEY_NEW: CODE_NEW}
        self.lambda_code: str | None = None  # overrides the code the key maps to
        self.lambda_statuses: list[str] = []  # LastUpdateStatus answers before Successful
        self.lambda_status = "Successful"

    def client(self, name: str, config: Any = None) -> Any:
        return self

    def describe_stacks(self, StackName: str) -> dict[str, Any]:
        assert StackName == deploy.WORKER["stackId"]
        status = self.statuses.pop(0) if self.statuses else self.status
        parameters = [{"ParameterKey": k, "ParameterValue": v} for k, v in self.values.items()]
        return {
            "Stacks": [{"StackId": self.stack_id, "StackStatus": status, "Parameters": parameters}]
        }

    def get_template(self, StackName: str, **kwargs: Any) -> dict[str, Any]:
        if "ChangeSetName" in kwargs and self.change_template is not None:
            return {"TemplateBody": json.dumps(self.change_template)}
        return {"TemplateBody": json.dumps(self.template)}

    def create_change_set(self, **request: Any) -> dict[str, Any]:
        self.requests.append(request)
        return {"Id": "change-" + request["ChangeSetName"]}

    def describe_change_set(
        self, StackName: str, ChangeSetName: str, **kwargs: Any
    ) -> dict[str, Any]:
        self.describes.append(kwargs)
        request = self.requests[-1]
        after = dict(self.values)
        for item in request["Parameters"]:
            if not item.get("UsePreviousValue"):
                after[item["ParameterKey"]] = item["ParameterValue"]
        after.update(self.parameter_override)
        changes = (
            [
                {
                    "ResourceChange": {
                        "LogicalResourceId": k,
                        "Action": "Modify",
                        "Replacement": "False",
                        "Details": self.function_details,
                    }
                }
                for k in FUNCTIONS
            ]
            + [
                {
                    "ResourceChange": {
                        "LogicalResourceId": k,
                        "Action": "Modify",
                        "Replacement": self.dependent_replacement,
                        "Details": self.dependent_details,
                    }
                }
                for k in DEPENDENTS
            ]
            + [{"ResourceChange": {"LogicalResourceId": k, **v}} for k, v in self.extra.items()]
        )
        return {
            "Status": "CREATE_COMPLETE",
            "ExecutionStatus": "AVAILABLE",
            "Changes": changes,
            "Parameters": [{"ParameterKey": k, "ParameterValue": v} for k, v in after.items()],
        }

    def execute_change_set(self, StackName: str, ChangeSetName: str) -> None:
        self.executed.append(ChangeSetName)
        if self.fail_update:
            self.status = "UPDATE_ROLLBACK_COMPLETE"
            return
        if self.template_after_execute is not None:
            self.template = self.template_after_execute
        if self.ignore_parameters:
            return
        for item in self.requests[-1]["Parameters"]:
            if not item.get("UsePreviousValue"):
                self.values[item["ParameterKey"]] = item["ParameterValue"]

    def delete_change_set(self, StackName: str, ChangeSetName: str) -> None:
        self.deleted.append(ChangeSetName)

    def get_function_configuration(self, FunctionName: str) -> dict[str, Any]:
        assert FunctionName in FUNCTIONS.values()
        status = self.lambda_statuses.pop(0) if self.lambda_statuses else self.lambda_status
        code = self.lambda_code or self.codes.get(self.values[deploy.WORKER_KEY], "code-unknown")
        return {"State": "Active", "LastUpdateStatus": status, "CodeSha256": code}


class Clock:
    """time.monotonic that moves 50 s per call, so every bounded wait reaches its deadline."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 50
        return self.now


class WorkerUnit(unittest.TestCase):
    def setUp(self) -> None:
        self.cf = Processing()
        patch = mock.patch.object(deploy.time, "sleep", lambda s: None)
        patch.start()
        self.addCleanup(patch.stop)

    def update(self, code_sha: str | None = CODE_NEW, state: Any = None) -> dict[str, Any]:
        return deploy.update_worker(
            self.cf, None, KEY_OLD, KEY_NEW, "DEPLOY-RUN-1-1", code_sha, state
        )

    def refused(self, label: str) -> None:
        with self.assertRaises(ValueError) as refused:
            self.update()
        self.assertEqual(str(refused.exception), label)
        self.assertEqual(self.cf.executed, [])

    def failed(self, label: str) -> None:
        with self.assertRaises(ValueError) as failed:
            self.update()
        self.assertEqual(str(failed.exception), label)

    def test_moves_only_the_package_key_with_the_live_template_and_the_narrow_role(self) -> None:
        state: dict[str, Any] = {}
        result = self.update(state=state)
        request = self.cf.requests[-1]
        self.assertRegex(request["ChangeSetName"], r"^deploy-worker-[0-9a-f]{8}$")
        self.assertIs(request["UsePreviousTemplate"], True)
        self.assertNotIn("TemplateBody", request)
        self.assertNotIn("TemplateURL", request)
        self.assertEqual(request["RoleARN"], deploy.WORKER["executionRoleArn"])
        self.assertEqual(request["StackName"], deploy.WORKER["stackId"])
        moved = [p for p in request["Parameters"] if not p.get("UsePreviousValue")]
        self.assertEqual(moved, [{"ParameterKey": deploy.WORKER_KEY, "ParameterValue": KEY_NEW}])
        self.assertEqual(self.cf.values[deploy.WORKER_KEY], KEY_NEW)
        self.assertTrue(state["workerExecuted"])
        self.assertEqual(result["functionCode"], {f: CODE_NEW for f in FUNCTIONS.values()})
        # Property paths are only listed with property values.
        self.assertTrue(all(d.get("IncludePropertyValues") is True for d in self.cf.describes))

    def test_a_stack_off_the_reviewed_template_is_refused_before_a_change_set(self) -> None:
        self.cf.template = {**PROCESSING_TEMPLATE, "Description": "drifted"}
        self.refused("processing_release_pending_use_attended_release")
        self.assertEqual(self.cf.requests, [])
        self.cf.template, self.cf.status = PROCESSING_TEMPLATE, "UPDATE_ROLLBACK_FAILED"
        self.refused("processing_release_pending_use_attended_release")
        # The P4-012 template (keys without the prefix) is no longer the reviewed one.
        self.cf.status = "UPDATE_COMPLETE"
        self.cf.template = json.loads(
            (
                deploy.ROOT / "infra/operations/p4-012/release/Processing.release.template.json"
            ).read_bytes()
        )
        self.refused("processing_release_pending_use_attended_release")

    def test_stack_binding_live_key_and_parameters_are_checked(self) -> None:
        cases: list[tuple[str, Any]] = [
            ("processing_stack_binding", lambda: setattr(self.cf, "stack_id", "other")),
            ("live_worker_key", lambda: self.cf.values.update({deploy.WORKER_KEY: "../x.zip"})),
            ("processing_parameters", lambda: self.cf.values.update({"Extra": "v"})),
            (
                "worker_not_on_source",
                lambda: self.cf.values.update(
                    {deploy.WORKER_KEY: "p6-002-worker/" + "3" * 64 + ".zip"}
                ),
            ),
        ]
        for label, tamper in cases:
            with self.subTest(label):
                self.setUp()
                tamper()
                with self.assertRaises(ValueError) as refused:
                    self.update()
                self.assertEqual(str(refused.exception), label)
                self.assertEqual(self.cf.requests, [])

    def test_keys_must_be_prefixed_sha256_names_and_differ(self) -> None:
        bare = "2" * 64 + ".zip"
        for before, after in (
            (KEY_OLD, KEY_OLD),
            ("x.zip", KEY_NEW),
            (KEY_OLD, "../a.zip"),
            (KEY_OLD, bare),
            (bare, KEY_NEW),
        ):
            with self.assertRaises(ValueError):
                deploy.update_worker(self.cf, None, before, after, "r")
        self.assertEqual(self.cf.requests, [])

    def test_a_change_set_touching_more_is_refused_and_deleted(self) -> None:
        cases: list[tuple[str, Any]] = [
            (
                "worker_change_set_resources",
                lambda: self.cf.extra.update(
                    {
                        "WorkerRoleDefaultPolicy1750E153": {
                            "Action": "Modify",
                            "Replacement": "False",
                            "Details": [],
                        }
                    }
                ),
            ),
            (
                "worker_change_set_property",
                lambda: setattr(
                    self.cf,
                    "function_details",
                    [{"Target": {"Path": "/Properties/Environment"}, "Evaluation": "Static"}],
                ),
            ),
            (
                "worker_change_set_property",
                lambda: setattr(
                    self.cf,
                    "function_details",
                    [
                        {
                            "Target": {"Attribute": "Properties", "Name": "Code"},
                            "Evaluation": "Static",
                        }
                    ],
                ),
            ),
            (
                "worker_change_set_dependent",
                lambda: setattr(
                    self.cf,
                    "dependent_details",
                    [{"Evaluation": "Static", "Target": {"Attribute": "Properties"}}],
                ),
            ),
            (
                "worker_change_set_dependent",
                lambda: setattr(self.cf, "dependent_replacement", "True"),
            ),
            (
                "worker_change_set_dependent",
                lambda: setattr(self.cf, "dependent_details", []),
            ),
            (
                "change_set_template",
                lambda: setattr(self.cf, "change_template", {**PROCESSING_TEMPLATE, "x": 1}),
            ),
            (
                "change_set_parameter_value",
                lambda: self.cf.parameter_override.update({"CleanupEventId": "other"}),
            ),
        ]
        for label, tamper in cases:
            with self.subTest(label):
                self.setUp()
                tamper()
                self.refused(label)
                self.assertEqual(len(self.cf.deleted), 1)

    def test_every_page_of_the_change_set_is_read(self) -> None:
        real = self.cf.describe_change_set
        tokens: list[Any] = []

        def paged(**kwargs: Any) -> dict[str, Any]:
            tokens.append(kwargs.get("NextToken"))
            answer = real(**kwargs)
            first, rest = answer["Changes"][len(FUNCTIONS) :], answer["Changes"][: len(FUNCTIONS)]
            if kwargs.get("NextToken") is None:
                return {**answer, "Changes": first, "NextToken": "page-2"}
            return {**answer, "Changes": rest}

        self.cf.describe_change_set = paged  # type: ignore[method-assign]
        self.assertEqual(self.update()["packageKey"], KEY_NEW)
        self.assertIn("page-2", tokens)

    def test_a_replaced_function_is_refused(self) -> None:
        real = self.cf.describe_change_set

        def replacing(**kwargs: Any) -> dict[str, Any]:
            answer = real(**kwargs)
            answer["Changes"][0]["ResourceChange"]["Replacement"] = "True"
            return answer

        self.cf.describe_change_set = replacing  # type: ignore[method-assign]
        self.refused("worker_change_set_function")

    def test_the_update_is_read_back(self) -> None:
        cases: list[tuple[str, Any]] = [
            ("worker_stack_update_failed", lambda: setattr(self.cf, "fail_update", True)),
            ("worker_parameter_readback", lambda: setattr(self.cf, "ignore_parameters", True)),
            (
                "worker_template_readback",
                lambda: setattr(self.cf, "template_after_execute", {**PROCESSING_TEMPLATE, "y": 1}),
            ),
            ("worker_code_readback", lambda: setattr(self.cf, "lambda_code", "code-other")),
            ("worker_function_not_active", lambda: setattr(self.cf, "lambda_status", "Failed")),
        ]
        for label, tamper in cases:
            with self.subTest(label):
                self.setUp()
                tamper()
                state: dict[str, Any] = {}
                with self.assertRaises(ValueError) as failed:
                    self.update(state=state)
                self.assertEqual(str(failed.exception), label)
                self.assertTrue(state["workerExecuted"])  # so run() rolls it back

    def test_it_waits_for_the_stack_and_the_functions_to_finish(self) -> None:
        # Two reads before the change set (template check, parameters), then the wait.
        self.cf.statuses = ["UPDATE_COMPLETE"] * 2 + ["UPDATE_IN_PROGRESS"] * 3
        self.cf.lambda_statuses = ["InProgress", "InProgress"]
        self.assertEqual(self.update()["packageKey"], KEY_NEW)
        self.assertEqual(self.cf.statuses, [])
        self.assertEqual(self.cf.lambda_statuses, [])

    def test_bounded_waits(self) -> None:
        with mock.patch.object(deploy.time, "monotonic", Clock()):
            self.cf.lambda_status = "InProgress"
            self.failed("worker_function_update_deadline")
        self.setUp()
        with mock.patch.object(deploy.time, "monotonic", Clock()):
            self.cf.statuses = ["UPDATE_COMPLETE"] * 2 + ["UPDATE_IN_PROGRESS"] * 100
            self.failed("worker_stack_update_deadline")

    def test_a_rollback_needs_no_new_code_readback(self) -> None:
        self.cf.lambda_code = "anything"
        self.assertEqual(self.update(code_sha=None)["packageKey"], KEY_NEW)


class RestoreWorker(unittest.TestCase):
    def setUp(self) -> None:
        self.cf = Processing()
        self.cf.values[deploy.WORKER_KEY] = KEY_NEW
        self.state = {"previousWorker": KEY_OLD, "previousCode": CODE_OLD}
        patch = mock.patch.object(deploy.time, "sleep", lambda s: None)
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_completed_move_is_undone_and_the_old_code_read_back(self) -> None:
        deploy.restore_worker(self.cf, None, self.state, "r")
        self.assertEqual(self.cf.values[deploy.WORKER_KEY], KEY_OLD)
        self.assertEqual(len(self.cf.executed), 1)
        self.cf.values[deploy.WORKER_KEY] = KEY_NEW
        self.cf.codes[KEY_OLD] = "code-replaced"
        with self.assertRaises(ValueError) as failed:
            deploy.restore_worker(self.cf, None, self.state, "r")
        self.assertEqual(str(failed.exception), "worker_code_readback")

    def test_an_update_cloudformation_rolled_back_needs_no_change_set(self) -> None:
        self.cf.values[deploy.WORKER_KEY] = KEY_OLD
        deploy.restore_worker(self.cf, None, self.state, "r")
        self.assertEqual(self.cf.requests, [])
        self.cf.codes[KEY_OLD] = "code-replaced"
        with self.assertRaises(ValueError) as failed:
            deploy.restore_worker(self.cf, None, self.state, "r")
        self.assertEqual(str(failed.exception), "worker_code_readback")

    def test_a_still_running_update_is_waited_out_first(self) -> None:
        self.cf.statuses = ["UPDATE_IN_PROGRESS", "UPDATE_IN_PROGRESS"]
        self.cf.lambda_statuses = ["InProgress"]
        deploy.restore_worker(self.cf, None, self.state, "r")
        self.assertEqual(self.cf.values[deploy.WORKER_KEY], KEY_OLD)
        self.setUp()
        with mock.patch.object(deploy.time, "monotonic", Clock()):
            self.cf.status = "UPDATE_IN_PROGRESS"
            with self.assertRaises(ValueError) as busy:
                deploy.restore_worker(self.cf, None, self.state, "r")
        self.assertEqual(str(busy.exception), "worker_stack_busy")
        self.assertEqual(self.cf.requests, [])

    def test_no_change_set_while_a_function_update_runs(self) -> None:
        self.cf.lambda_statuses = ["InProgress", "InProgress", "InProgress"]
        real = self.cf.create_change_set
        pending: list[int] = []

        def create(**request: Any) -> dict[str, Any]:
            pending.append(len(self.cf.lambda_statuses))
            return real(**request)

        self.cf.create_change_set = create  # type: ignore[method-assign]
        deploy.restore_worker(self.cf, None, self.state, "r")
        self.assertEqual(pending, [0])
        self.assertEqual(self.cf.values[deploy.WORKER_KEY], KEY_OLD)

    def test_worker_code_requires_both_functions_on_one_package(self) -> None:
        self.assertEqual(deploy.worker_code(self.cf, None), CODE_NEW)
        answers = iter(["a", "b"])
        real = self.cf.get_function_configuration
        self.cf.get_function_configuration = lambda FunctionName: {  # type: ignore[method-assign]
            **real(FunctionName),
            "CodeSha256": next(answers),
        }
        with self.assertRaises(ValueError) as refused:
            deploy.worker_code(self.cf, None)
        self.assertEqual(str(refused.exception), "worker_functions_differ")


class WorkerPackage(unittest.TestCase):
    """The sealed ZIP is verified for this commit and uploaded as p6-002-worker/<sha256>.zip,
    upload first (a HEAD of a missing key is 403 without ListBucket), never over an existing
    object."""

    def setUp(self) -> None:
        import tempfile
        import zipfile

        import worker_artifacts

        self.wa = worker_artifacts
        self.dir = Path(tempfile.mkdtemp())
        with zipfile.ZipFile(self.dir / "worker.zip", "w") as package:
            package.writestr("index.py", "handler = None\n")
            package.writestr("marathon_api/worker/lambda_handler.py", "\n")
        sealed = worker_artifacts.seal(self.dir / "worker.zip", SOURCE)
        (self.dir / worker_artifacts.MANIFEST).write_text(json.dumps(sealed))
        self.sealed = sealed
        self.puts: list[dict[str, Any]] = []
        self.heads = 0
        self.existing: dict[str, Any] | None = None
        self.put_error: tuple[str, int] | None = None

    def client(self, name: str, config: Any = None) -> Any:
        assert name == "s3"
        return self

    def put_object(self, **kwargs: Any) -> None:
        from botocore.exceptions import ClientError

        self.puts.append(kwargs)
        if self.put_error:
            code, status = self.put_error
            raise ClientError(
                {"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": status}},
                "PutObject",
            )
        if self.existing is not None:
            raise ClientError(
                {
                    "Error": {"Code": "PreconditionFailed"},
                    "ResponseMetadata": {"HTTPStatusCode": 412},
                },
                "PutObject",
            )

    def head_object(self, **kwargs: Any) -> dict[str, Any]:
        assert kwargs["ExpectedBucketOwner"] == deploy.ACCOUNT
        assert kwargs["Key"].startswith("p6-002-worker/")
        self.heads += 1
        assert self.existing is not None
        return self.existing

    def upload(self) -> bool:
        sealed = self.wa.verify(self.dir, SOURCE)
        return deploy.upload_worker(self, None, self.dir, sealed)

    def test_uploads_under_the_prefix_without_overwriting_and_without_a_head(self) -> None:
        self.assertTrue(self.upload())
        self.assertEqual(
            self.sealed["packageKey"], "p6-002-worker/" + self.sealed["zipSha256"] + ".zip"
        )
        put = self.puts[0]
        self.assertEqual(
            (put["Bucket"], put["Key"]), (deploy.WORKER["packageBucket"], self.sealed["packageKey"])
        )
        self.assertEqual(put["IfNoneMatch"], "*")
        self.assertEqual(put["ChecksumSHA256"], self.sealed["codeSha256"])
        self.assertEqual(put["ExpectedBucketOwner"], deploy.ACCOUNT)
        self.assertEqual(self.heads, 0)

    def test_an_identical_existing_package_is_reused(self) -> None:
        self.existing = {
            "ContentLength": self.sealed["bytes"],
            "ChecksumSHA256": self.sealed["codeSha256"],
        }
        self.assertFalse(self.upload())
        self.assertEqual(self.heads, 1)

    def test_an_existing_package_differing_in_size_or_checksum_is_refused(self) -> None:
        for existing in (
            {"ContentLength": 1, "ChecksumSHA256": self.sealed["codeSha256"]},
            {"ContentLength": self.sealed["bytes"], "ChecksumSHA256": "other"},
            {"ContentLength": self.sealed["bytes"]},
        ):
            with self.subTest(existing):
                self.existing = existing
                with self.assertRaises(ValueError) as refused:
                    self.upload()
                self.assertEqual(str(refused.exception), "existing_worker_package_differs")

    def test_other_upload_errors_are_refused(self) -> None:
        for error in (("AccessDenied", 403), ("ConditionalRequestConflict", 409)):
            with self.subTest(error):
                self.put_error = error
                with self.assertRaises(ValueError) as refused:
                    self.upload()
                self.assertEqual(str(refused.exception), "worker_package_upload")
        self.assertEqual(self.heads, 0)

    def test_the_package_must_be_sealed_for_this_commit_and_unchanged(self) -> None:
        import zipfile

        with self.assertRaises(ValueError) as refused:
            self.wa.verify(self.dir, LIVE)
        self.assertEqual(str(refused.exception), "worker_source_binding")
        with zipfile.ZipFile(self.dir / "worker.zip", "a") as package:
            package.writestr("marathon_api/extra.py", "\n")
        with self.assertRaises(ValueError) as refused:
            self.wa.verify(self.dir, SOURCE)
        self.assertEqual(str(refused.exception), "worker_manifest_binding")

    def test_seal_refusals(self) -> None:
        import zipfile

        with zipfile.ZipFile(self.dir / "other.zip", "w") as package:
            package.writestr("index.py", "\n")
        (self.dir / "empty.zip").write_bytes(b"")
        (self.dir / "corrupt.zip").write_bytes(b"PK\x03\x04not a zip")
        (self.dir / "link.zip").symlink_to(self.dir / "worker.zip")
        cases = [
            ("worker_source_sha", self.dir / "worker.zip", "B" * 40),
            ("worker_archive_entries", self.dir / "other.zip", SOURCE),
            ("worker_archive_size", self.dir / "empty.zip", SOURCE),
            ("worker_archive", self.dir / "link.zip", SOURCE),
            ("worker_archive", self.dir / "missing.zip", SOURCE),
        ]
        for label, path, sha in cases:
            with self.subTest(label):
                with self.assertRaises(ValueError) as refused:
                    self.wa.seal(path, sha)
                self.assertEqual(str(refused.exception), label)
        with self.assertRaises(Exception):  # noqa: B017  (zipfile.BadZipFile)
            self.wa.seal(self.dir / "corrupt.zip", SOURCE)

    def test_verify_requires_the_schema_and_the_prefixed_key(self) -> None:
        manifest = self.dir / self.wa.MANIFEST
        manifest.write_text(json.dumps({**self.sealed, "schema": "other"}))
        with self.assertRaises(ValueError) as refused:
            self.wa.verify(self.dir, SOURCE)
        self.assertEqual(str(refused.exception), "worker_manifest")
        manifest.write_text(
            json.dumps({**self.sealed, "packageKey": self.sealed["zipSha256"] + ".zip"})
        )
        with self.assertRaises(ValueError) as refused:
            self.wa.verify(self.dir, SOURCE)
        self.assertEqual(str(refused.exception), "worker_manifest_binding")

    def test_the_seal_command_never_overwrites_a_manifest(self) -> None:
        argv = [
            "worker_artifacts.py",
            "seal",
            "--archive",
            str(self.dir / "worker.zip"),
            "--source-sha",
            SOURCE,
            "--output",
            str(self.dir / self.wa.MANIFEST),
        ]
        with mock.patch.object(self.wa.sys, "argv", argv):
            with self.assertRaises(ValueError) as refused:
                self.wa.main()
        self.assertEqual(str(refused.exception), "worker_manifest_exists")


class WorkerBinding(unittest.TestCase):
    def test_the_package_prefix_is_one_value(self) -> None:
        import worker_artifacts
        import worker_templates

        prefix = deploy.WORKER["packagePrefix"]
        self.assertEqual(worker_artifacts.PREFIX, prefix)
        self.assertEqual(worker_templates.PREFIX, prefix)

    def test_worker_json_names_the_release_template_and_the_functions_in_it(self) -> None:
        resources = PROCESSING_TEMPLATE["Resources"]
        for logical, name in FUNCTIONS.items():
            properties = resources[logical]["Properties"]
            self.assertEqual(resources[logical]["Type"], "AWS::Lambda::Function")
            self.assertEqual(properties["FunctionName"], name)
            self.assertEqual(properties["Code"]["S3Key"], {"Ref": deploy.WORKER_KEY})
        lambdas = {k for k, v in resources.items() if v["Type"] == "AWS::Lambda::Function"}
        self.assertEqual(lambdas, set(FUNCTIONS))  # every function runs the one package
        for logical in DEPENDENTS:
            self.assertIn(
                resources[logical]["Type"], {"AWS::Events::Rule", "AWS::Lambda::Permission"}
            )
        self.assertTrue(
            deploy.WORKER["executionRoleArn"].endswith(
                "/marathon-photo/dev/MarathonPhotoDev-WorkerDeployExecution"
            )
        )
