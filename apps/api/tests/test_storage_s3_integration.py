"""Explicitly opt-in synthetic probes against approved, existing P3-002 dev buckets.

Never provisions resources or deletes objects. Successful probes leave synthetic objects
for owner-controlled retention/cleanup; aborted multipart data is discarded by S3.
"""

import base64
import hashlib
import os
from urllib.request import Request, urlopen
from uuid import uuid4

import boto3
import pytest

from marathon_api.storage import CompletedPart, Namespace, S3Storage, generate_key

pytestmark = pytest.mark.skipif(
    os.environ.get("MARATHON_RUN_S3_INTEGRATION") != "approved-development-only",
    reason="Live S3 probes require explicit authorization and development configuration",
)


def test_existing_p3_002_development_buckets():
    # All configuration and provider credentials remain outside the repository.
    required = [
        "MARATHON_S3_TEST_ORIGINALS_BUCKET",
        "MARATHON_S3_TEST_PREVIEWS_BUCKET",
        "MARATHON_S3_TEST_ACCOUNT_ID",
    ]
    if not all(os.environ.get(name) for name in required):
        pytest.fail("Live S3 probe configuration is incomplete", pytrace=False)
    org, event = uuid4(), uuid4()
    store = S3Storage(os.environ[required[0]], os.environ[required[1]], org, event)
    region = "us-east-1"
    try:
        identity = boto3.client("sts", region_name=region).get_caller_identity()
        if identity["Account"] != os.environ[required[2]]:
            pytest.fail("Live S3 probe account does not match", pytrace=False)
        client = boto3.client("s3", region_name=region)
        for bucket in (os.environ[required[0]], os.environ[required[1]]):
            tags = {
                item["Key"]: item["Value"]
                for item in client.get_bucket_tagging(Bucket=bucket)["TagSet"]
            }
            if any(
                tags.get(k) != v
                for k, v in {"env": "dev", "project": "marathon-photo", "task": "P3-002"}.items()
            ):
                pytest.fail("Live S3 probe requires P3-002 development bucket tags", pytrace=False)
            location = client.get_bucket_location(Bucket=bucket)["LocationConstraint"]
            if location not in (None, "us-east-1"):
                pytest.fail("Live S3 probe requires the approved development region", pytrace=False)
        data = b"Synthetic P3-004 probe; no participant data."
        for namespace in (Namespace.ORIGINALS, Namespace.PREVIEWS, Namespace.THUMBNAILS):
            key = generate_key(org, event, namespace)
            store.put(key, data)
            if store.head(key).size != len(data) or store.get(key) != data:
                pytest.fail("Live S3 object roundtrip failed", pytrace=False)
        upload = store.initiate_multipart()
        completed = False
        try:
            checksum = base64.b64encode(hashlib.sha256(data).digest()).decode()
            url = store.presign_part(
                upload, 1, content_length=len(data), checksum_sha256=checksum, expires_in=60
            )
            headers = {"x-amz-checksum-sha256": checksum}
            with urlopen(Request(url, data=data, method="PUT", headers=headers), timeout=30) as r:
                etag = r.headers["ETag"]
            store.complete_multipart(upload, [CompletedPart(1, etag, checksum)])
            completed = True
            if store.get(upload.key) != data:
                pytest.fail("Live S3 multipart roundtrip failed", pytrace=False)
        finally:
            if not completed:
                store.abort_multipart(upload)
        store.abort_multipart(store.initiate_multipart())
    except Exception:
        # Raw SDK/urllib errors may contain identifiers or signed URLs.
        pytest.fail("Live S3 probe failed; inspect authorized private diagnostics", pytrace=False)
