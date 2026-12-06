"""Local HTTP contract and interruption QA; no AWS endpoints or database mocks."""

import base64
import hashlib
import importlib.util
import json
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

import pytest

SPEC = importlib.util.spec_from_file_location(
    "hosted_load", Path(__file__).with_name("hosted_throughput.py")
)
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


@pytest.fixture
def contract(tmp_path):
    org, event = str(uuid4()), str(uuid4())
    state = {"batches": {}, "sessions": {}, "puts": 0, "session_posts": 0}
    scope = {
        "organization_id": org,
        "event_id": event,
        "originals_bucket": "synthetic-test-only",
        "photos": 5,
        "batch_size": 2,
        "expires_at": "2999-01-01T00:00:00+00:00",
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, body, status=200, headers=None):
            raw = json.dumps(body).encode()
            self.send_response(status)
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path.endswith("/organizations"):
                return self.reply(
                    {
                        "items": [
                            {
                                "organizationId": org,
                                "organizationName": "Demo Sports Pakistan",
                                "role": "photographer",
                            }
                        ]
                    }
                )
            suffix = self.path.split(event)[-1]
            if suffix == "":
                return self.reply({"organizationId": org, "name": "Demo Karachi Marathon 2027"})
            if suffix == "/upload-window":
                return self.reply({"isOpen": True})
            if "/upload-batches/" in suffix:
                batch = state["batches"][suffix.split("/")[2]]
                if suffix.endswith("/progress"):
                    body = dict.fromkeys(m.COUNTERS, 0)
                    body.update(
                        eventId=event,
                        batchId=batch["id"],
                        uploadedCount=len(batch["sessions"]),
                        acceptedPhotoCount=len(batch["sessions"]),
                    )
                    return self.reply(body)
                return self.reply(batch)
            return self.reply(state["sessions"][suffix.split("/")[2]])

        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            body = json.loads(raw) if raw else {}
            suffix = self.path.split(event)[-1]
            if suffix == "/upload-batches":
                row = {
                    "id": body["batchId"],
                    "eventId": event,
                    "sessions": [],
                    "status": "uploading",
                }
                state["batches"][row["id"]] = row
            elif suffix.endswith("/sessions"):
                state["session_posts"] += 1
                batch = state["batches"][suffix.split("/")[2]]
                row = {"id": body["uploadId"], "uploadBatchId": batch["id"], "status": "initiated"}
                state["sessions"][row["id"]] = row
                batch["sessions"].append(row)
            elif suffix.endswith("/parts"):
                session = state["sessions"][suffix.split("/")[2]]
                session.update(checksum=body["checksumSha256"], length=body["contentLength"])
                query = urllib.parse.urlencode(
                    {
                        "partNumber": "1",
                        "uploadId": session["id"],
                        "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
                        "X-Amz-SignedHeaders": "content-length;host;x-amz-checksum-sha256",
                        "X-Amz-Expires": "900",
                        "X-Amz-Credential": "TESTONLY/20261206/us-east-1/s3/aws4_request",
                    }
                )
                row = {
                    "partNumber": 1,
                    "url": "https://synthetic-test-only.s3.us-east-1.amazonaws.com"
                    f"/originals/{org}/{event}/{'a' * 32}.bin?{query}",
                }
            elif "/upload-batches/" in suffix:
                row = state["batches"][suffix.split("/")[2]]
                row["status"] = "processing"
            else:
                row = state["sessions"][suffix.split("/")[2]]
                assert body["parts"][0]["checksumSha256"] == row["checksum"]
                row["status"] = "completed"
            self.reply(row)

        def do_PUT(self):
            # Never accept a staff token on the storage transport.
            assert "Authorization" not in self.headers
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            assert (
                base64.b64encode(hashlib.sha256(raw).digest()).decode()
                == self.headers["x-amz-checksum-sha256"]
            )
            state["puts"] += 1
            self.reply({}, headers={"ETag": '"' + hashlib.md5(raw).hexdigest() + '"'})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}"
    scope["api_origin"] = origin

    class LocalTransport(m.Transport):
        fail = None

        def request(self, method, url, body=None, headers=None):
            if method == "PUT":
                m.validate_s3_url(url, scope)
                url = origin + "/storage"
            result = super().request(method, url, body, headers)
            if self.fail == "session" and method == "POST" and url.endswith("/sessions"):
                self.fail = None
                raise m.Stop("simulated_lost_response")
            if self.fail == "put" and method == "PUT":
                self.fail = None
                raise m.Stop("simulated_lost_response")
            return result

    journal = m.Journal(tmp_path / "journal.enc.json", "synthetic test passphrase only", "a" * 64)
    transport = LocalTransport()
    try:
        yield scope, state, journal, transport
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_full_local_contract_and_resume(contract):
    scope, state, journal, transport = contract
    driver = m.Driver(scope, journal, "test-token", transport)
    driver.upload()
    assert len(state["batches"]) == 3
    assert state["puts"] == state["session_posts"] == 5
    assert driver.observe(0)["decision"] == "PASS"
    driver.upload()
    assert state["puts"] == state["session_posts"] == 5
    encrypted = journal.path.read_text()
    assert "test-token" not in encrypted and scope["event_id"] not in encrypted
    restored = m.Journal(journal.path, "synthetic test passphrase only", "a" * 64)
    assert restored.state == journal.state
    with pytest.raises(m.Stop, match="journal_authentication_failed"):
        m.Journal(journal.path, "synthetic test passphrase only", "b" * 64)


def test_session_lost_response_readback_no_duplicate(contract):
    scope, state, journal, transport = contract
    transport.fail = "session"
    driver = m.Driver(scope, journal, "test-token", transport)
    with pytest.raises(m.Stop, match="simulated"):
        driver.upload()
    assert journal.state["pending"]["label"] == "session"
    driver.upload()
    assert state["session_posts"] == state["puts"] == 5


def test_unknown_s3_outcome_never_replayed(contract):
    scope, state, journal, transport = contract
    transport.fail = "put"
    driver = m.Driver(scope, journal, "test-token", transport)
    with pytest.raises(m.Stop, match="simulated"):
        driver.upload()
    assert state["puts"] == 1
    with pytest.raises(m.Stop, match="s3_put_outcome_unknown"):
        driver.upload()
    assert state["puts"] == 1


def test_synthetic_generation_is_deterministic_and_unique():
    generated = [m.synthetic_jpeg("test-only", n, 64, 64) for n in range(50)]
    assert len({m.sha(b) for b in generated}) == 50
    assert generated[0] == m.synthetic_jpeg("test-only", 0, 64, 64)


def test_destination_validation(contract):
    scope, _, _, _ = contract
    for url in [
        "https://evil.invalid/",
        "http://synthetic-test-only.s3.us-east-1.amazonaws.com/",
        "https://synthetic-test-only.s3.us-east-1.amazonaws.com.evil.invalid/",
    ]:
        with pytest.raises(m.Stop):
            m.validate_s3_url(url, scope)


def test_redirect_is_not_followed(tmp_path):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            requests.append(self.path)
            self.send_response(302)
            self.send_header("Location", "/unsafe")
            self.end_headers()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with pytest.raises(m.Stop, match="http_302"):
            m.Transport().request("GET", f"http://127.0.0.1:{server.server_port}/start")
        assert requests == ["/start"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_near_expiry_reauth_is_before_next_request(contract):
    import jwt

    scope, _, journal, transport = contract
    called = []
    expired = jwt.encode({"exp": time.time() + 1}, "local-test-only" * 3, algorithm="HS256")
    fresh = jwt.encode({"exp": time.time() + 10000}, "local-test-only" * 3, algorithm="HS256")

    def reauth():
        called.append(True)
        return fresh

    driver = m.Driver(scope, journal, expired, transport, reauth)
    driver.check_authority()
    assert called == [True]
    assert driver.token == fresh


def test_exclusive_lock_and_safe_release(tmp_path):
    path = tmp_path / "journal.enc.json"
    with m.RunLock(path):
        with pytest.raises(m.Stop, match="journal_locked"):
            with m.RunLock(path):
                raise AssertionError("unreachable")
    assert not Path(str(path) + ".lock").exists()


def test_live_artifact_binding_rejects_wrong_digest():
    class ECS:
        def describe_services(self, **kwargs):
            return {
                "services": [
                    {
                        "runningCount": 1,
                        "desiredCount": 1,
                        "pendingCount": 0,
                        "taskDefinition": "approved",
                        "deployments": [{"rolloutState": "COMPLETED"}],
                    }
                ]
            }

        def list_tasks(self, **kwargs):
            return {"taskArns": ["task"]}

        def describe_tasks(self, **kwargs):
            return {
                "tasks": [
                    {
                        "taskDefinitionArn": "approved",
                        "containers": [{"name": "api", "imageDigest": "sha256:" + "a" * 64}],
                    }
                ]
            }

    class Worker:
        def get_function_configuration(self, **kwargs):
            return {
                "State": "Active",
                "LastUpdateStatus": "Successful",
                "CodeSha256": base64.b64encode(bytes.fromhex("b" * 64)).decode(),
            }

    scope = {"api_image_sha256": "a" * 64, "worker_package_sha256": "b" * 64}
    m.verify_deployed_artifacts(scope, ECS(), Worker())
    scope["api_image_sha256"] = "c" * 64
    with pytest.raises(m.Stop, match="api_image_binding"):
        m.verify_deployed_artifacts(scope, ECS(), Worker())


def test_failed_reauth_leaves_nothing_pending_and_resumes(contract):
    import jwt

    scope, state, journal, transport = contract
    expired = jwt.encode({"exp": time.time() + 1}, "local-test-only" * 3, algorithm="HS256")
    fresh = jwt.encode({"exp": time.time() + 10000}, "local-test-only" * 3, algorithm="HS256")

    def failing():
        raise m.Stop("simulated_wrong_password")

    driver = m.Driver(scope, journal, expired, transport, failing)
    with pytest.raises(m.Stop, match="simulated_wrong_password"):
        driver.write("batch", "/upload-batches", {"batchId": str(uuid4())})
    assert journal.state["pending"] is None
    m.Driver(scope, journal, fresh, transport).upload()
    assert state["puts"] == state["session_posts"] == 5


def test_expired_approval_stops_before_mutation(contract):
    scope, state, journal, transport = contract
    scope["expires_at"] = "2000-01-01T00:00:00+00:00"
    driver = m.Driver(scope, journal, "test-token", transport)
    with pytest.raises(m.Stop, match="approval_expired"):
        driver.upload()
    assert journal.state["pending"] is None and state["session_posts"] == 0


def test_observe_reports_phase_timing_from_first_put(contract):
    scope, _, journal, transport = contract
    driver = m.Driver(scope, journal, "test-token", transport)
    journal.state["started"] -= 3600  # journal created long before uploading
    driver.upload()
    result = driver.observe(0)
    assert result["decision"] == "PASS"
    assert result["elapsed_seconds"] < 60
    assert result["upload_phase_seconds"] is not None
    assert len(result["seal_times_relative_seconds"]) == 3
    assert result["validation_jobs_queued_by_server_on_complete"] is True


def test_observe_skips_uncreated_batch(contract):
    scope, _, journal, transport = contract
    driver = m.Driver(scope, journal, "test-token", transport)
    journal.state["batches"].append(
        {"id": str(uuid4()), "created": False, "sealed": False, "uploads": []}
    )
    assert driver.observe(0)["decision"] == "INCOMPLETE_PENDING_PROCESSING"


def test_scope_requires_matching_upload_approval_reference():
    scope = {
        "schema": "marathon-photo/hosted-load-approval/v1",
        "account": m.ACCOUNT,
        "region": m.REGION,
        "api_origin": m.API,
        "synthetic_only": True,
        "processing_approval_reference": "P",
        "cleanup_approval_reference": "C",
        "upload_approval_reference": "PENDING-OWNER",
    }
    with pytest.raises(m.Stop, match="synthetic_processing_cleanup_approval_required"):
        m.validate_scope(scope)


def test_destination_accepts_boto3_us_east_1_global_host(contract):
    scope, _, _, _ = contract
    path = f"/originals/{scope['organization_id']}/{scope['event_id']}/{'a' * 32}.bin"
    query = (
        "partNumber=1&uploadId=u&X-Amz-Algorithm=AWS4-HMAC-SHA256"
        "&X-Amz-SignedHeaders=content-length%3Bhost%3Bx-amz-checksum-sha256&X-Amz-Expires=300"
        "&X-Amz-Credential=AKIAEXAMPLE%2F20261206%2Fus-east-1%2Fs3%2Faws4_request"
    )
    for host in (
        "synthetic-test-only.s3.amazonaws.com",
        "synthetic-test-only.s3.us-east-1.amazonaws.com",
    ):
        m.validate_s3_url(f"https://{host}{path}?{query}", scope)
    for host in ("other.s3.amazonaws.com", "synthetic-test-only.s3.eu-west-1.amazonaws.com"):
        with pytest.raises(m.Stop, match="s3_destination"):
            m.validate_s3_url(f"https://{host}{path}?{query}", scope)
