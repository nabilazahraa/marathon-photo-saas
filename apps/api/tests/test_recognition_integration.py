"""Opt-in live DetectText probe: generated pixels only; no buckets or participant data."""

import os
from io import BytesIO

import boto3
import pytest
from botocore.config import Config
from PIL import Image, ImageDraw, ImageFont

from marathon_api.storage import _redact_storage_logs
from marathon_api.worker.recognition import RekognitionRecognition


@pytest.mark.skipif(
    os.environ.get("MARATHON_RUN_REKOGNITION_INTEGRATION") != "approved-development-only",
    reason="Live DetectText requires separate owner AWS authorization",
)
def test_live_detect_text_generated_bib_in_authorized_development_account():
    account = os.environ.get("MARATHON_REKOGNITION_TEST_ACCOUNT_ID", "")
    if len(account) != 12 or not account.isascii() or not account.isdigit():
        pytest.fail("Approved development account configuration is required", pytrace=False)
    _redact_storage_logs()
    config = Config(
        connect_timeout=3,
        read_timeout=10,
        retries={"max_attempts": 2},
        ignore_configured_endpoint_urls=True,
    )
    try:
        if (
            boto3.client("sts", region_name="us-east-1", config=config).get_caller_identity()[
                "Account"
            ]
            != account
        ):
            pytest.fail("Development account verification failed", pytrace=False)
        image = Image.new("RGB", (800, 400), "white")
        ImageDraw.Draw(image).text(
            (100, 100), "0001", font=ImageFont.load_default(size=160), fill="black"
        )
        output = BytesIO()
        image.save(output, "JPEG")
        result = RekognitionRecognition(
            boto3.client("rekognition", region_name="us-east-1", config=config)
        ).detect(output.getvalue())
        if not any(d.text == "0001" for d in result):
            pytest.fail("Generated synthetic bib was not recognized", pytrace=False)
    except Exception:
        pytest.fail("Authorized DetectText probe failed", pytrace=False)
