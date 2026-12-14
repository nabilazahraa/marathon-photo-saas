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
from test_events import JPEG, PNG, headers

from marathon_api import aws_clients
from marathon_api.main import create_app
from marathon_api.routers import events as events_router
from marathon_api.storage import S3Storage, StorageError


class MemoryS3:
    def __init__(self, fail: bool = False) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.fail = fail
        self.fail_reads = False
        self.deny_deletes = False
        self.deleted: list[tuple[str, str]] = []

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

    def delete_object(self, *, Bucket: str, Key: str) -> dict:
        if self.deny_deletes:
            raise ClientError({"Error": {"Code": "AccessDenied", "Message": Key}}, "DeleteObject")
        self.deleted.append((Bucket, Key))
        self.objects.pop((Bucket, Key), None)
        return {}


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
    # One client per region for the process, not one per request.
    again = aws_clients.storage_client(config, ORG_A, EVENT_A, purpose="branding")
    assert again is aws_clients.storage_client(config, ORG_A, EVENT_A, purpose="preview")


def test_hosted_replace_and_remove_delete_the_old_object(s3_settings, seeded, monkeypatch):
    s3, calls = MemoryS3(), []
    cover = f"/v1/organizer/events/{EVENT_A}/branding/cover"
    jpeg = {**headers(), "Content-Type": "image/jpeg"}
    with hosted_client(s3_settings, monkeypatch, s3, calls) as client:
        assert client.put(cover, content=JPEG, headers=jpeg).status_code == 200
        ((_, first),) = s3.objects
        assert client.put(cover, content=JPEG, headers=jpeg).status_code == 200
        ((_, second),) = s3.objects  # the first cover is gone, only the new one is left
        assert second != first and ("synthetic-originals", first) in s3.deleted
        assert client.get(cover, headers=headers()).status_code == 200
        assert client.delete(cover, headers=headers()).status_code == 200
    assert s3.objects == {}
    assert ("synthetic-originals", second) in s3.deleted
    assert all(key.startswith(f"branding/{ORG_A}/{EVENT_A}/cover-") for _, key in s3.deleted)


def test_hosted_cleanup_failure_never_fails_the_request(s3_settings, seeded, monkeypatch, caplog):
    """Until the API role may delete branding objects, S3 refuses: the change still saves,
    the old file stays, and the log names neither the key nor the S3 error."""
    s3, calls = MemoryS3(), []
    logo = f"/v1/organizer/events/{EVENT_A}/branding/logo"
    png = {**headers(), "Content-Type": "image/png"}
    with hosted_client(s3_settings, monkeypatch, s3, calls) as client:
        assert client.put(logo, content=PNG, headers=png).status_code == 200
        s3.deny_deletes = True
        caplog.clear()
        replaced = client.put(logo, content=PNG, headers=png)
        assert replaced.status_code == 200, replaced.text
        removed = client.delete(logo, headers=headers())
        assert removed.status_code == 200 and removed.json()["hasLogo"] is False
    assert len(s3.objects) == 2  # both files remain, unreferenced
    assert "event branding object cleanup failed" in caplog.text
    assert "branding/" not in caplog.text and "AccessDenied" not in caplog.text
