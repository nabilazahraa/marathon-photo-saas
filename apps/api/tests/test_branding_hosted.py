"""P4-007: event branding on the hosted stack (S3 backend), which used to answer 503.

S3 is replaced by an in-memory client behind the real S3Storage, so key scoping, bucket
choice and re-encoding are the production code paths; no AWS call is made.
"""

from io import BytesIO
from types import SimpleNamespace
from uuid import UUID

import pytest
from botocore.exceptions import ClientError
from conftest import EVENT_A, ORG_A, TestVerifier
from fastapi.testclient import TestClient
from PIL import Image
from test_events import PNG, headers

from marathon_api import aws_clients
from marathon_api.main import create_app
from marathon_api.routers import events as events_router
from marathon_api.storage import S3Storage, StorageError


class MemoryS3:
    def __init__(self, fail: bool = False) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.fail = fail
        self.fail_reads = False

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, **_: object) -> dict:
        if self.fail:
            raise RuntimeError(f"denied {Bucket}/{Key}")
        self.objects[(Bucket, Key)] = Body
        return {}

    def get_object(self, *, Bucket: str, Key: str) -> dict:
        if self.fail or self.fail_reads:
            raise RuntimeError(f"denied {Bucket}/{Key}")
        if (Bucket, Key) not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": BytesIO(self.objects[(Bucket, Key)])}


@pytest.fixture
def s3_settings(settings):
    return settings.model_copy(
        update={
            "object_storage_backend": "s3",
            "branding_storage_dir": "",
            "originals_bucket": "synthetic-originals",
            "previews_bucket": "synthetic-previews",
        }
    )


def hosted_client(s3_settings, monkeypatch, s3: MemoryS3, calls: list):
    def fake_create_storage(config, org, event, *, purpose="upload"):
        calls.append((org, event, purpose))
        return S3Storage(config.originals_bucket, config.previews_bucket, org, event, client=s3)

    monkeypatch.setattr(events_router, "create_storage", fake_create_storage)
    return TestClient(
        create_app(s3_settings, verifier=TestVerifier()), base_url="https://testserver"
    )


def test_hosted_branding_round_trip_uses_scoped_s3(s3_settings, seeded, monkeypatch):
    s3, calls = MemoryS3(), []
    logo = f"/v1/organizer/events/{EVENT_A}/branding/logo"
    with hosted_client(s3_settings, monkeypatch, s3, calls) as client:
        put = client.put(logo, content=PNG, headers={**headers(), "Content-Type": "image/png"})
        assert put.status_code == 200, put.text
        assert put.json()["hasLogo"] is True and "branding/" not in put.text
        fetched = client.get(logo, headers=headers("photographer-a"))
        assert fetched.status_code == 200
        assert client.get(logo, headers=headers("owner-b")).status_code == 404
    with Image.open(BytesIO(fetched.content)) as image:
        assert image.format == "PNG" and image.size == (4, 4)
    # One object, in the originals bucket under this organization's and event's prefix.
    ((bucket, key),) = s3.objects
    assert bucket == "synthetic-originals"
    assert key.startswith(f"branding/{ORG_A}/{EVENT_A}/logo-") and key.endswith(".png")
    assert all(
        (UUID(str(org)), UUID(str(event)), purpose) == (ORG_A, EVENT_A, "branding")
        for org, event, purpose in calls
    )


def test_hosted_branding_storage_failure_is_a_generic_503(s3_settings, seeded, monkeypatch, caplog):
    s3, calls = MemoryS3(fail=True), []
    logo = f"/v1/organizer/events/{EVENT_A}/branding/logo"
    with hosted_client(s3_settings, monkeypatch, s3, calls) as client:
        put = client.put(logo, content=PNG, headers={**headers(), "Content-Type": "image/png"})
    assert put.status_code == 503
    assert "synthetic-originals" not in put.text and "branding/" not in put.text
    assert "denied" not in caplog.text


def test_hosted_branding_read_failures(s3_settings, seeded, monkeypatch, caplog):
    s3, calls = MemoryS3(), []
    logo = f"/v1/organizer/events/{EVENT_A}/branding/logo"
    with hosted_client(s3_settings, monkeypatch, s3, calls) as client:
        put = client.put(logo, content=PNG, headers={**headers(), "Content-Type": "image/png"})
        assert put.status_code == 200, put.text
        s3.fail_reads = True
        failed = client.get(logo, headers=headers())
        assert failed.status_code == 503
        assert "synthetic-originals" not in failed.text and "branding/" not in failed.text
        s3.fail_reads = False
        s3.objects.clear()  # the saved key no longer exists in the bucket
        assert client.get(logo, headers=headers()).status_code == 404
    assert "denied" not in caplog.text


def test_branding_purpose_uses_ambient_credentials_only():
    # No database needed: storage_client reads only the region from settings.
    config = SimpleNamespace(aws_region="eu-west-2")
    assert aws_clients.storage_client(config, ORG_A, EVENT_A, purpose="branding") is not None
    with pytest.raises(StorageError):
        aws_clients.storage_client(config, ORG_A, EVENT_A, purpose="anything-else")
