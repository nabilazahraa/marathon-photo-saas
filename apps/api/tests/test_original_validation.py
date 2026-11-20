"""Synthetic images only: full decode, JPEG policy, metadata and resource bounds."""

import hashlib
from datetime import UTC, datetime
from io import BytesIO
from zoneinfo import ZoneInfo

import pytest
from PIL import Image, ImageFile

from marathon_api.worker import validation
from marathon_api.worker.validation import InvalidOriginal, validate_original


def image_bytes(*, format="JPEG", mode="RGB", exif=None, progressive=False):
    stream = BytesIO()
    Image.new(mode, (32, 24)).save(
        stream, format=format, **({"exif": exif} if exif else {}), progressive=progressive
    )
    return stream.getvalue()


def decode(data, zone="Asia/Karachi"):
    return validate_original(data, event_timezone=ZoneInfo(zone))


@pytest.mark.parametrize(
    "mode,progressive", [("RGB", False), ("RGB", True), ("L", False), ("CMYK", False)]
)
def test_valid_jpeg_computes_real_metadata_without_modifying_original(mode, progressive):
    data = image_bytes(mode=mode, progressive=progressive)
    before = bytes(data)
    metadata = decode(data)
    assert metadata.sha256 == hashlib.sha256(before).digest()
    assert metadata.byte_size == len(before)
    assert (metadata.width, metadata.height) == (32, 24)
    assert metadata.captured_at is None and data == before
    assert metadata.sha256.hex() not in repr(metadata)


@pytest.mark.parametrize("format", ["PNG", "WEBP", "GIF", "TIFF", "BMP"])
def test_actual_format_is_enforced_even_if_client_names_it_jpeg(format):
    with pytest.raises(InvalidOriginal, match="unsupported_format"):
        decode(image_bytes(format=format))


@pytest.mark.parametrize(
    "data", [b"", b"not an image", b"\xff\xd8\xff\xd9", b"\xff\xd8" + b"x" * 1000]
)
def test_corrupt_bytes_are_rejected_with_no_decoder_context(data):
    with pytest.raises(InvalidOriginal) as caught:
        decode(data)
    assert caught.value.__context__ is None
    assert caught.value.code == "invalid_image"


@pytest.mark.parametrize("truncate", [2, 20, 100])
def test_truncated_pixel_stream_rejected_even_with_foreign_permissive_global(monkeypatch, truncate):
    monkeypatch.setattr(ImageFile, "LOAD_TRUNCATED_IMAGES", True)
    with pytest.raises(InvalidOriginal, match="invalid_image"):
        decode(image_bytes()[:-truncate])


def test_present_eoi_does_not_replace_actual_entropy_decoding():
    data = image_bytes()
    # Remove an entropy-coding table while preserving SOI/EOI and dimensions.
    position = data.index(b"\xff\xc4")
    length = int.from_bytes(data[position + 2 : position + 4], "big")
    damaged = data[:position] + data[position + length + 2 :]
    # JPEG decoders may supply standard Huffman tables; destroy the scan instead.
    scan = damaged.index(b"\xff\xda")
    damaged = damaged[:scan] + b"\xff\xd9"
    with pytest.raises(InvalidOriginal):
        decode(damaged)


def test_compressed_and_decoded_size_limits(monkeypatch):
    data = image_bytes()
    monkeypatch.setattr(validation, "MAX_ORIGINAL_BYTES", len(data) - 1)
    with pytest.raises(InvalidOriginal, match="image_too_large"):
        decode(data)
    monkeypatch.setattr(validation, "MAX_ORIGINAL_BYTES", len(data))
    monkeypatch.setattr(validation, "MAX_ORIGINAL_PIXELS", 32 * 24 - 1)
    with pytest.raises(InvalidOriginal, match="image_too_large"):
        decode(data)
    monkeypatch.setattr(validation, "MAX_ORIGINAL_PIXELS", 32 * 24)
    assert decode(data).byte_size == len(data)


@pytest.mark.parametrize(
    "tags,zone,expected",
    [
        (
            {36867: "2026:11:20 14:30:00", 36881: "+05:00"},
            "UTC",
            datetime(2026, 11, 20, 9, 30, tzinfo=UTC),
        ),
        (
            {36867: "2026:11:20 14:30:00", 37521: "1234567"},
            "Asia/Karachi",
            datetime(2026, 11, 20, 9, 30, 0, 123456, tzinfo=UTC),
        ),
        ({306: "2026:11:20 14:30:00"}, "Asia/Karachi", datetime(2026, 11, 20, 9, 30, tzinfo=UTC)),
        (
            {36868: "2026:11:20 14:30:00", 36882: "-04:30"},
            "UTC",
            datetime(2026, 11, 20, 19, tzinfo=UTC),
        ),
        ({36867: "2026:11:01 01:30:00"}, "America/New_York", None),
        ({36867: "2026:03:08 02:30:00"}, "America/New_York", None),
        ({36867: "not a timestamp"}, "UTC", None),
        ({36867: "2026:11:20 14:30:00", 36881: "+14:30"}, "UTC", None),
        ({36867: "2026:11:20 14:30:00", 36881: "bad-offset"}, "UTC", None),
    ],
)
def test_optional_capture_time_with_explicit_or_event_timezone(tags, zone, expected):
    exif = Image.Exif()
    for key, value in tags.items():
        exif[key] = value
    assert decode(image_bytes(exif=exif), zone).captured_at == expected


def test_standard_nested_exif_ifd_and_no_private_diagnostics(caplog):
    exif = Image.Exif()
    exif[34665] = {36867: "2026:11:20 14:30:00", 36881: "+05:00"}
    exif[270] = "synthetic-private-metadata"
    result = decode(image_bytes(exif=exif))
    assert result.captured_at == datetime(2026, 11, 20, 9, 30, tzinfo=UTC)
    assert "synthetic-private" not in repr(result) + caplog.text
