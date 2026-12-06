"""Approved synthetic hosted uploads through supported photographer APIs.

Default plan is offline. Execute requires exact source/scope approval; no processing
activation, queue receive, database operations or automatic mutation retries occur.
Unknown outcomes stop. Encrypted journals are portable; passwords/tokens/URLs are not saved.
"""

from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import hmac
import json
import logging
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4

ACCOUNT = "089296488629"
REGION = "us-east-1"
API = "https://avz7w6ob2i.execute-api.us-east-1.amazonaws.com"
COUNTERS = (
    "uploadAttemptCount",
    "uploadedCount",
    "acceptedPhotoCount",
    "uploadingCount",
    "validationPendingCount",
    "rejectedCount",
    "duplicateCount",
    "validationFailedCount",
    "abandonedCount",
    "processingCount",
    "processingFailedCount",
    "failedCount",
    "publishedCount",
)


class Stop(RuntimeError):
    """Fixed diagnostic label only."""


def require(value, label):
    if not value:
        raise Stop(label)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def validate_scope(s):
    require(s.get("schema") == "marathon-photo/hosted-load-approval/v1", "scope_schema")
    require(
        s.get("account") == ACCOUNT and s.get("region") == REGION and s.get("api_origin") == API,
        "scope_target",
    )
    require(
        s.get("synthetic_only") is True
        and s.get("processing_approval_reference")
        and s.get("cleanup_approval_reference")
        and re.fullmatch(r"[A-Za-z0-9_.:/-]{8,160}", s.get("upload_approval_reference", ""))
        and not s["upload_approval_reference"].startswith("PENDING"),
        "synthetic_processing_cleanup_approval_required",
    )
    require(type(s.get("photos")) is int and 1 <= s["photos"] <= 10000, "photo_limit")
    require(type(s.get("batch_size")) is int and 1 <= s["batch_size"] <= 2000, "batch_limit")
    require(
        type(s.get("observe_seconds")) is int and 1 <= s["observe_seconds"] <= 21600,
        "observation_limit",
    )
    require(s.get("username", "").endswith("@example.invalid"), "synthetic_identity_required")
    for key in ("organization_id", "event_id", "subject"):
        require(str(UUID(s[key])) == s[key], "scope_uuid")
    for key in ("api_image_sha256", "worker_package_sha256"):
        require(re.fullmatch(r"[a-f0-9]{64}", s.get(key, "")), "artifact_binding")
    patterns = {
        "issuer": r"https://cognito-idp\.us-east-1\.amazonaws\.com/us-east-1_[A-Za-z0-9]+",
        "client_id": r"[a-z0-9]{10,128}",
        "client_secret_arn": (
            r"arn:aws:secretsmanager:us-east-1:089296488629:secret:"
            r"marathon-photo/dev/cognito-web-client-[A-Za-z0-9]{6}"
        ),
        "originals_bucket": r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]",
    }
    for key, pattern in patterns.items():
        require(re.fullmatch(pattern, s.get(key, "")), "configuration_binding")
    expiry = datetime.fromisoformat(s["expires_at"])
    require(
        expiry.tzinfo is not None and 0 < (expiry - datetime.now(UTC)).total_seconds() <= 86400,
        "approval_expired_or_overlong",
    )


def synthetic_jpeg(seed, index, width=1600, height=1067):
    """Reproducible synthetic noise/gradient/index; no people, metadata or files."""
    from PIL import Image, ImageDraw

    noise = Image.frombytes(
        "L", (width, height), random.Random(f"{seed}:{index}").randbytes(width * height)
    )
    gradient = Image.linear_gradient("L").resize((width, height))
    image = Image.merge("RGB", (noise, gradient, Image.blend(noise, gradient, 0.5)))
    ImageDraw.Draw(image).text((width // 3, height // 3), f"SYN {index:06d}", fill="white")
    buffer = BytesIO()
    image.save(buffer, "JPEG", quality=85)
    data = buffer.getvalue()
    require(0 < len(data) <= 10 * 1024 * 1024, "synthetic_size")
    return data


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Transport:
    def __init__(self):
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(self, method, url, body=None, headers=None):
        try:
            req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
            with self.opener.open(req, timeout=30) as response:
                raw = response.read(2_000_001)
                require(len(raw) <= 2_000_000, "response_limit")
                return response.status, dict(response.headers), raw
        except urllib.error.HTTPError as error:
            error.close()
            raise Stop(f"http_{error.code}_inspect_without_retry") from None
        except (OSError, urllib.error.URLError):
            raise Stop("transport_outcome_unknown_inspect_without_retry") from None


class Journal:
    def __init__(self, path, passphrase, scope_hash):
        import PIL
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

        self.path = Path(path)
        self.aad = ("marathon-hosted-load-v1:" + scope_hash).encode()
        envelope = json.loads(self.path.read_text()) if self.path.exists() else None
        self.salt = base64.b64decode(envelope["salt"]) if envelope else os.urandom(16)
        require(len(passphrase) >= 20, "journal_passphrase_minimum_20_characters")
        self.key = Scrypt(salt=self.salt, length=32, n=2**15, r=8, p=1).derive(passphrase.encode())
        if envelope:
            try:
                self.state = json.loads(
                    AESGCM(self.key).decrypt(
                        base64.b64decode(envelope["nonce"]),
                        base64.b64decode(envelope["ciphertext"]),
                        self.aad,
                    )
                )
            except Exception:
                raise Stop("journal_authentication_failed") from None
            require(self.state["pillow_version"] == PIL.__version__, "generation_runtime_changed")
        else:
            self.state = {
                "seed": uuid4().hex,
                "batches": [],
                "pending": None,
                "started": time.time(),
                "uploaded_bytes": 0,
                "pillow_version": PIL.__version__,
            }
            self.save()

    def save(self):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        nonce = os.urandom(12)
        envelope = {
            "salt": base64.b64encode(self.salt).decode(),
            "nonce": base64.b64encode(nonce).decode(),
            "ciphertext": base64.b64encode(
                AESGCM(self.key).encrypt(nonce, json.dumps(self.state).encode(), self.aad)
            ).decode(),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + "." + uuid4().hex + ".tmp")
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump(envelope, stream)
            stream.flush()
            os.fsync(stream.fileno())
        for attempt in range(5):
            try:
                os.replace(temporary, self.path)
                break
            except PermissionError:
                if attempt == 4:
                    raise Stop("journal_atomic_save_failed_inspect_without_retry") from None
                # Windows scanners can briefly hold a replaced file. This retries only
                # the local atomic rename, never an HTTP request or cloud mutation.
                time.sleep(0.05 * (attempt + 1))


class RunLock:
    """Exclusive per-journal lock. Released on exit (including Ctrl-C); an interruption
    is evidenced by the journal's pending entry, not by the lock. A lock left by a killed
    process is never removed automatically."""

    def __init__(self, journal):
        self.path = Path(str(journal) + ".lock")

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with self.path.open("x", encoding="utf-8") as stream:
                stream.write(str(os.getpid()))
        except FileExistsError:
            raise Stop("journal_locked_inspect_existing_process") from None
        return self

    def __exit__(self, *args):
        self.path.unlink()


def require_unexpired(s):
    """Recheck approval expiry before every mutation and observation pass."""
    require(datetime.fromisoformat(s["expires_at"]) > datetime.now(UTC), "approval_expired")


def validate_s3_url(url, s):
    p = urllib.parse.urlsplit(url)
    require(
        p.scheme == "https"
        # Boto3 presigns us-east-1 with the global virtual-hosted endpoint; accept it and
        # the regional form for the exact bucket only.
        and p.netloc
        in (
            f"{s['originals_bucket']}.s3.amazonaws.com",
            f"{s['originals_bucket']}.s3.{REGION}.amazonaws.com",
        )
        and not p.fragment,
        "s3_destination",
    )
    prefix = f"/originals/{s['organization_id']}/{s['event_id']}/"
    require(re.fullmatch(re.escape(prefix) + r"[a-f0-9]{32}\.bin", p.path), "s3_namespace")
    q = urllib.parse.parse_qs(p.query, strict_parsing=True)
    require(all(len(v) == 1 for v in q.values()), "s3_duplicate_query")
    require(q.get("partNumber") == ["1"] and q.get("uploadId"), "s3_part_binding")
    require(
        q.get("X-Amz-Algorithm") == ["AWS4-HMAC-SHA256"]
        and q.get("X-Amz-SignedHeaders") == ["content-length;host;x-amz-checksum-sha256"],
        "s3_signed_headers",
    )
    require(1 <= int(q.get("X-Amz-Expires", ["0"])[0]) <= 900, "s3_expiry")
    require(
        re.fullmatch(
            r"[A-Z0-9]+/\d{8}/us-east-1/s3/aws4_request", q.get("X-Amz-Credential", [""])[0]
        ),
        "s3_region",
    )


def sign_in(s, profile, transport):
    import boto3
    import jwt
    from botocore.config import Config

    for name in ("boto3", "botocore", "urllib3"):
        logging.getLogger(name).setLevel(logging.CRITICAL)
    session = boto3.Session(profile_name=profile, region_name=REGION)
    config = Config(
        connect_timeout=5,
        read_timeout=10,
        retries={"total_max_attempts": 1},
        ignore_configured_endpoint_urls=True,
    )
    require(
        session.client("sts", config=config).get_caller_identity()["Account"] == ACCOUNT,
        "aws_account_mismatch",
    )
    verify_deployed_artifacts(
        s, session.client("ecs", config=config), session.client("lambda", config=config)
    )
    raw = session.client("secretsmanager", config=config).get_secret_value(
        SecretId=s["client_secret_arn"]
    )
    secret = json.loads(raw["SecretString"])
    require(
        raw.get("ARN") == s["client_secret_arn"] and "AWSCURRENT" in raw.get("VersionStages", []),
        "secret_version_binding",
    )
    require(
        set(secret) == {"clientId", "clientSecret"} and secret["clientId"] == s["client_id"],
        "secret_client_binding",
    )
    client_secret = secret["clientSecret"]
    require(isinstance(client_secret, str) and client_secret, "client_secret_schema")
    secret_hash = base64.b64encode(
        hmac.new(
            client_secret.encode(), (s["username"] + s["client_id"]).encode(), hashlib.sha256
        ).digest()
    ).decode()
    params = {
        "USERNAME": s["username"],
        "PASSWORD": getpass.getpass("Photographer password: "),
        "PREFERRED_CHALLENGE": "PASSWORD",
        "SECRET_HASH": secret_hash,
    }
    try:
        result = session.client("cognito-idp", config=config).initiate_auth(
            AuthFlow="USER_AUTH", ClientId=s["client_id"], AuthParameters=params
        )
    finally:
        params.clear()
        secret.clear()
        client_secret = None
    require("AuthenticationResult" in result, "additional_cognito_challenge_refused")
    token = result["AuthenticationResult"]["AccessToken"]
    _, _, raw = transport.request("GET", s["issuer"] + "/.well-known/jwks.json")
    header = jwt.get_unverified_header(token)
    keys = [k for k in json.loads(raw)["keys"] if k.get("kid") == header.get("kid")]
    require(len(keys) == 1, "cognito_signing_key")
    claims = jwt.decode(
        token,
        jwt.PyJWK.from_dict(keys[0]).key,
        algorithms=["RS256"],
        issuer=s["issuer"],
        options={
            "verify_aud": False,
            "require": ["sub", "exp", "iat", "iss", "token_use", "client_id"],
        },
    )
    require(
        claims["sub"] == s["subject"]
        and claims["token_use"] == "access"
        and claims["client_id"] == s["client_id"],
        "exact_subject_binding",
    )
    return token


def verify_deployed_artifacts(scope, ecs, worker):
    """Readbacks bind the approved bytes to every serving task and the worker."""
    response = ecs.describe_services(
        cluster="marathon-photo-dev", services=["marathon-photo-dev-api"]
    )
    require(not response.get("failures") and len(response["services"]) == 1, "api_service_readback")
    service = response["services"][0]
    require(
        service["runningCount"] == service["desiredCount"] > 0
        and service["pendingCount"] == 0
        and len(service["deployments"]) == 1
        and service["deployments"][0].get("rolloutState") == "COMPLETED",
        "api_rollout_incomplete",
    )
    task_arns = ecs.list_tasks(
        cluster="marathon-photo-dev", serviceName="marathon-photo-dev-api", desiredStatus="RUNNING"
    )
    require(not task_arns.get("nextToken") and task_arns.get("taskArns"), "api_task_inventory")
    tasks = ecs.describe_tasks(cluster="marathon-photo-dev", tasks=task_arns["taskArns"])
    require(
        not tasks.get("failures") and len(tasks["tasks"]) == service["runningCount"],
        "api_task_count",
    )
    for task in tasks["tasks"]:
        require(
            task["taskDefinitionArn"] == service["taskDefinition"], "api_task_definition_binding"
        )
        containers = [c for c in task["containers"] if c["name"] == "api"]
        require(
            len(containers) == 1
            and containers[0].get("imageDigest") == "sha256:" + scope["api_image_sha256"],
            "api_image_binding",
        )
    configuration = worker.get_function_configuration(FunctionName="marathon-photo-dev-worker")
    require(
        configuration["State"] == "Active" and configuration["LastUpdateStatus"] == "Successful",
        "worker_update_incomplete",
    )
    require(
        base64.b64decode(configuration["CodeSha256"], validate=True).hex()
        == scope["worker_package_sha256"],
        "worker_package_binding",
    )


class Driver:
    def __init__(self, scope, journal, token, transport, reauthenticate=None):
        self.s, self.j, self.token, self.t = scope, journal, token, transport
        self.reauthenticate = reauthenticate
        self.base = scope["api_origin"] + "/v1/organizer/events/" + scope["event_id"]

    def refresh(self):
        """Re-sign-in when near expiry. Runs before a pending mutation is recorded, so a
        failed re-sign-in (wrong password, rollout in progress) stops with nothing pending."""
        if self.reauthenticate:
            import jwt

            expiry = jwt.decode(self.token, options={"verify_signature": False})["exp"]
            if expiry - time.time() < 300:
                self.token = self.reauthenticate()

    def api(self, method, suffix="", body=None, refresh=True):
        if refresh:
            self.refresh()
        headers = {"Accept": "application/json", "Authorization": "Bearer " + self.token}
        if body is not None:
            headers["Content-Type"] = "application/json"
        _, _, raw = self.t.request(
            method,
            self.base + suffix,
            json.dumps(body).encode() if body is not None else None,
            headers,
        )
        return json.loads(raw)

    def check_authority(self):
        event = self.api("GET")  # api() refreshes a near-expiry token first.
        require(
            event.get("organizationId") == self.s["organization_id"]
            and event.get("name") == "Demo Karachi Marathon 2027",
            "event_binding",
        )
        _, _, raw = self.t.request(
            "GET",
            self.s["api_origin"] + "/v1/organizer/organizations",
            headers={"Authorization": "Bearer " + self.token, "Accept": "application/json"},
        )
        rows = [
            r
            for r in json.loads(raw)["items"]
            if r.get("organizationId") == self.s["organization_id"]
            and r.get("organizationName") == "Demo Sports Pakistan"
            and r.get("role") == "photographer"
        ]
        require(len(rows) == 1, "photographer_membership_binding")
        require(self.api("GET", "/upload-window").get("isOpen") is True, "upload_window_closed")

    def ack(self):
        self.j.state["pending"] = None
        self.j.save()

    def write(self, label, suffix, body=None):
        require(self.j.state["pending"] is None, "pending_mutation_inspect_without_retry")
        require_unexpired(self.s)
        self.refresh()
        require_unexpired(self.s)  # refresh() may block on a password prompt.
        self.j.state["pending"] = {"label": label, "suffix": suffix}
        self.j.save()
        return self.api("POST", suffix, body, refresh=False)

    def mark(self, key):
        """Record phase timestamps (first PUT, last completion, seals) for observe()."""
        now = time.time()
        if key == "seals":
            self.j.state.setdefault("seals", []).append(now)
        elif key == "first_put_at":
            self.j.state.setdefault(key, now)
        else:
            self.j.state[key] = now

    def recover(self):
        p = self.j.state["pending"]
        if not p:
            return
        label, suffix = p["label"], p["suffix"]
        batch = self.j.state["batches"][-1]
        if label == "batch":
            row = self.api("GET", "/upload-batches/" + batch["id"])
            require(
                row["id"] == batch["id"] and row["eventId"] == self.s["event_id"],
                "batch_recovery_binding",
            )
            batch["created"] = True
        elif label == "session":
            row = self.api("GET", suffix.removesuffix("/sessions"))
            upload = batch["uploads"][-1]
            require(
                any(r["id"] == upload["id"] for r in row["sessions"]), "session_outcome_unknown"
            )
            upload["stage"] = "created"
        elif label == "complete":
            row = self.api("GET", suffix.removesuffix("/complete"))
            require(row["status"] == "completed", "completion_outcome_unknown")
            batch["uploads"][-1]["stage"] = "completed"
            self.mark("last_complete_at")
        elif label == "seal":
            row = self.api("GET", suffix.removesuffix("/complete"))
            require(row["status"] in ("processing", "completed", "failed"), "seal_outcome_unknown")
            batch["sealed"] = True
            self.mark("seals")
        elif label == "sign":
            row = self.api("GET", suffix.removesuffix("/parts"))
            require(row["status"] in ("initiated", "uploading"), "sign_outcome_unknown")
        else:
            raise Stop("s3_put_outcome_unknown_inspect_without_retry")
        self.ack()

    def upload(self):
        self.check_authority()
        self.recover()
        for start in range(0, self.s["photos"], self.s["batch_size"]):
            number = start // self.s["batch_size"]
            if len(self.j.state["batches"]) <= number:
                self.j.state["batches"].append(
                    {"id": str(uuid4()), "created": False, "sealed": False, "uploads": []}
                )
                self.j.save()
            batch = self.j.state["batches"][number]
            bp = "/upload-batches/" + batch["id"]
            if not batch["created"]:
                row = self.write("batch", "/upload-batches", {"batchId": batch["id"]})
                require(
                    row["id"] == batch["id"] and row["eventId"] == self.s["event_id"],
                    "batch_binding",
                )
                batch["created"] = True
                self.ack()
            for index in range(start, min(start + self.s["batch_size"], self.s["photos"])):
                offset = index - start
                if len(batch["uploads"]) <= offset:
                    batch["uploads"].append({"id": str(uuid4()), "stage": "new"})
                    self.j.save()
                upload = batch["uploads"][offset]
                path = "/uploads/" + upload["id"]
                if upload["stage"] == "completed":
                    continue
                data = synthetic_jpeg(self.j.state["seed"], index)
                checksum = base64.b64encode(hashlib.sha256(data).digest()).decode()
                if upload["stage"] == "new":
                    row = self.write(
                        "session",
                        bp + "/sessions",
                        {"uploadId": upload["id"], "sourceFilename": f"synthetic-{index:06d}.jpg"},
                    )
                    require(
                        row["id"] == upload["id"] and row["uploadBatchId"] == batch["id"],
                        "upload_binding",
                    )
                    upload["stage"] = "created"
                    self.ack()
                if upload["stage"] == "created":
                    signed = self.write(
                        "sign",
                        path + "/parts",
                        {"partNumber": 1, "contentLength": len(data), "checksumSha256": checksum},
                    )
                    require(signed["partNumber"] == 1, "part_binding")
                    validate_s3_url(signed["url"], self.s)
                    self.ack()
                    require_unexpired(self.s)
                    self.mark("first_put_at")
                    self.j.state["pending"] = {"label": "s3_put", "suffix": path}
                    self.j.save()
                    _, headers, _ = self.t.request(
                        "PUT",
                        signed["url"],
                        data,
                        {"Content-Length": str(len(data)), "x-amz-checksum-sha256": checksum},
                    )
                    etag = next((v for k, v in headers.items() if k.lower() == "etag"), "")
                    require(re.fullmatch(r'"?[a-fA-F0-9]{32}"?', etag), "s3_etag")
                    upload.update(stage="uploaded", etag=etag, size=len(data))
                    self.ack()
                if upload["stage"] == "uploaded":
                    row = self.write(
                        "complete",
                        path + "/complete",
                        {
                            "parts": [
                                {
                                    "partNumber": 1,
                                    "etag": upload["etag"],
                                    "checksumSha256": checksum,
                                }
                            ]
                        },
                    )
                    require(row["status"] == "completed", "upload_completion")
                    upload["stage"] = "completed"
                    self.mark("last_complete_at")
                    self.ack()
            if not batch["sealed"]:
                row = self.write("seal", bp + "/complete")
                require(row["status"] in ("processing", "completed", "failed"), "batch_seal")
                batch["sealed"] = True
                self.mark("seals")
                self.ack()
            print(json.dumps({"sealed_batches": number + 1}), flush=True)

    def observe(self, seconds):
        deadline = time.monotonic() + seconds
        while True:
            require_unexpired(self.s)
            counts = dict.fromkeys(COUNTERS, 0)
            for batch in self.j.state["batches"]:
                if not batch["created"]:
                    continue
                row = self.api("GET", "/upload-batches/" + batch["id"] + "/progress")
                require(
                    row["batchId"] == batch["id"] and row["eventId"] == self.s["event_id"],
                    "progress_binding",
                )
                for key in COUNTERS:
                    require(type(row[key]) is int and row[key] >= 0, "progress_counter")
                    counts[key] += row[key]
            st = self.j.state
            now = time.time()
            first_put = st.get("first_put_at")
            if counts["acceptedPhotoCount"] == self.s["photos"]:
                st.setdefault("all_accepted_at", now)
            accepted_end = st.get("all_accepted_at", now)
            elapsed = (accepted_end - first_put) if first_put else 0.0
            result = {
                "schema": "marathon-photo/hosted-throughput-observed/v1",
                "counts": counts,
                # Measured from the first S3 PUT, not journal creation, so prompts and
                # gaps before uploading do not dilute the rate.
                "elapsed_seconds": round(elapsed, 3),
                "upload_phase_seconds": (
                    round(st["last_complete_at"] - first_put, 3)
                    if first_put and st.get("last_complete_at")
                    else None
                ),
                "validation_tail_seconds": (
                    round(st["all_accepted_at"] - st["last_complete_at"], 3)
                    if st.get("all_accepted_at") and st.get("last_complete_at")
                    else None
                ),
                "seal_times_relative_seconds": [
                    round(t - first_put, 3) for t in st.get("seals", []) if first_put
                ],
                "uploaded_bytes": sum(
                    u.get("size", 0)
                    for b in self.j.state["batches"]
                    for u in b["uploads"]
                    if u["stage"] == "completed"
                ),
                "accepted_photos_per_second": round(
                    counts["acceptedPhotoCount"] / max(elapsed, 1), 4
                ),
                # Rate is validation acceptance only; processing/publication latency is
                # measured from worker metrics, not these counters.
                "rate_basis": "validation_acceptance_from_first_put",
                # Wall-clock figures include resume gaps and re-sign-in prompts; the count
                # of runs (approval references appended per start) qualifies them.
                "runs": len(st.get("approval_references", [])),
                "all_photos_accepted": "all_accepted_at" in st,
                "processing_activated_by_adapter": False,
                "validation_jobs_queued_by_server_on_complete": True,
                "inflight_uploads": 1,
            }
            self.j.state["last_observation"] = result
            self.j.save()
            if counts["uploadedCount"] == self.s["photos"] and not any(
                counts[k] for k in ("uploadingCount", "validationPendingCount", "processingCount")
            ):
                result["decision"] = (
                    "PASS"
                    if (
                        counts["acceptedPhotoCount"] == self.s["photos"]
                        and counts["failedCount"]
                        == counts["duplicateCount"]
                        == counts["rejectedCount"]
                        == 0
                    )
                    else "FAIL"
                )
                self.j.save()
                return result
            if time.monotonic() >= deadline:
                result["decision"] = "INCOMPLETE_PENDING_PROCESSING"
                self.j.save()
                return result
            time.sleep(min(15, max(0, deadline - time.monotonic())))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=("plan", "execute", "observe"))
    p.add_argument("--scope", type=Path, required=True)
    p.add_argument("--scope-sha256", required=True)
    p.add_argument("--source-sha256", required=True)
    p.add_argument("--profile", default="marathon-dev")
    p.add_argument("--journal", type=Path)
    p.add_argument("--approval-reference")
    a = p.parse_args()
    try:
        raw = a.scope.read_bytes()
        require(sha(raw) == a.scope_sha256, "scope_hash_mismatch")
        require(sha(Path(__file__).read_bytes()) == a.source_sha256, "source_hash_mismatch")
        scope = json.loads(raw)
        validate_scope(scope)
        if a.command == "plan":
            print(
                json.dumps(
                    {
                        "prepared_not_executed": True,
                        "photos": scope["photos"],
                        "batches": (scope["photos"] + scope["batch_size"] - 1)
                        // scope["batch_size"],
                        "inflight_uploads": 1,
                        "automatic_mutation_retries": 0,
                    }
                )
            )
            return 0
        require(
            a.journal
            and re.fullmatch(r"[A-Za-z0-9_.:/-]{8,160}", a.approval_reference or "")
            and not a.approval_reference.startswith("PENDING")
            and a.approval_reference == scope["upload_approval_reference"],
            "owner_approval_required",
        )
        require(sys.stdin.isatty(), "interactive_console_required")
        if a.command == "observe":
            require(a.journal.exists(), "existing_journal_required")
        with RunLock(a.journal):
            journal = Journal(
                a.journal, getpass.getpass("Journal passphrase (20+ characters): "), a.scope_sha256
            )
            journal.state.setdefault("approval_references", []).append(a.approval_reference)
            journal.save()
            transport = Transport()
            driver = Driver(
                scope,
                journal,
                sign_in(scope, a.profile, transport),
                transport,
                reauthenticate=lambda: sign_in(scope, a.profile, transport),
            )
            if a.command == "execute":
                driver.upload()
            result = driver.observe(scope["observe_seconds"])
            print(json.dumps(result))
            return 0 if result["decision"] == "PASS" else 2
    except Stop as error:
        print(
            json.dumps({"stopped": True, "label": str(error), "inspect_without_blind_retry": True})
        )
        return 1
    except Exception:
        print(
            json.dumps({"stopped": True, "label": "adapter_failed_sanitized_inspect_without_retry"})
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
