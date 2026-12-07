"""Synthetic images only: full decode, JPEG policy, metadata and resource bounds."""

import hashlib
import time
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


def test_pixel_cap_fits_the_1024_mb_worker():
    # P3-007 M1: 80 MP progressive decodes measured near the 1024 MB Lambda limit.
    assert validation.MAX_ORIGINAL_PIXELS == 40_000_000


def test_scan_count_walks_segments_without_decoding():
    assert validation._scan_count(image_bytes(), 64) == 1
    progressive = validation._scan_count(image_bytes(progressive=True), 64)
    assert 1 < progressive <= 64
    # Stops counting once over the limit.
    assert validation._scan_count(image_bytes(progressive=True), 1) == 2
    with pytest.raises(InvalidOriginal):
        validation._scan_count(b"\xff\xd8\xff\xda\x00\x08", 64)


def test_progressive_scan_limit_is_enforced_before_decoding(monkeypatch):
    data = image_bytes(progressive=True)
    scans = validation._scan_count(data, 1000)
    monkeypatch.setattr(validation, "MAX_JPEG_SCANS", scans)
    assert decode(data).byte_size == len(data)
    monkeypatch.setattr(validation, "MAX_JPEG_SCANS", scans - 1)
    monkeypatch.setattr(ImageFile.ImageFile, "load", lambda self: pytest.fail("decoded pixels"))
    with pytest.raises(InvalidOriginal, match="image_too_large"):
        decode(data)


def test_crafted_scan_flood_is_rejected():
    data = image_bytes(progressive=True)
    start = data.rindex(b"\xff\xda")
    scan = data[start:-2]  # Final scan up to, not including, EOI.
    flooded = data[:-2] + scan * (validation.MAX_JPEG_SCANS + 1) + b"\xff\xd9"
    assert len(flooded) < validation.MAX_ORIGINAL_BYTES
    with pytest.raises(InvalidOriginal, match="image_too_large"):
        decode(flooded)


@pytest.mark.parametrize(
    "padding",
    [
        b"\xff\x00" * 2_500_000,
        b"\xff" * 5_000_000,
        b"\xff\xd0" * 2_500_000,
        b"\xff\xfe\x00\x02" * 1_250_000,
    ],
    ids=["stuffing", "fill", "restart", "segment-flood"],
)
def test_scan_counter_is_linear_on_crafted_marker_runs(padding):
    # Review finding (PR #36): per-byte Python loops let crafted 0xFF runs burn seconds.
    header = image_bytes()
    scan = header.index(b"\xff\xda")
    length = int.from_bytes(header[scan + 2 : scan + 4], "big")
    crafted = header[: scan + 2 + length] + padding + b"\xff\xd9"
    started = time.perf_counter()
    try:
        validation._scan_count(crafted, 64)
    except InvalidOriginal:
        pass
    # Generous bound for slow CI; the per-byte loop it replaces took seconds at this size.
    assert time.perf_counter() - started < 2.0


def test_segment_flood_is_rejected_before_decoding():
    data = image_bytes()
    flooded = data[:2] + b"\xff\xfe\x00\x02" * (validation.MAX_JPEG_SEGMENTS + 1) + data[2:]
    with pytest.raises(InvalidOriginal, match="image_too_large"):
        decode(flooded)


def test_scans_cannot_hide_inside_ff00_wrappers():
    # Delta-review finding (PR #36): a fake FF00 "segment" length hid scans that libjpeg decodes.
    data = image_bytes(progressive=True)
    first = data.index(b"\xff\xda")
    scans = data[first:-2]
    hidden = b"\xff\x00" + (len(scans) + 2).to_bytes(2, "big") + scans
    crafted = data[:first] + hidden * (validation.MAX_JPEG_SCANS // 2) + data[first:]
    with pytest.raises(InvalidOriginal):
        validation._scan_count(crafted, validation.MAX_JPEG_SCANS)
    with pytest.raises(InvalidOriginal):
        decode(crafted)


def test_stray_bytes_between_segments_are_tolerated_like_libjpeg():
    data = image_bytes()
    scan = data.index(b"\xff\xda")
    assert validation._scan_count(data[:scan] + b"\x00\x00" + data[scan:], 64) == 1


def test_decoder_mode_is_checked_before_pixels_load(monkeypatch):
    monkeypatch.setattr(validation, "ALLOWED_MODES", frozenset({"RGB"}))
    with pytest.raises(InvalidOriginal, match="unsupported_format"):
        decode(image_bytes(mode="L"))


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


def mpo_bytes(primary=(32, 24), secondary=(16, 12)):
    stream = BytesIO()
    first = Image.new("RGB", primary, (200, 10, 10))
    first.save(stream, format="MPO", save_all=True, append_images=[Image.new("RGB", secondary)])
    return stream.getvalue()


def test_mpo_primary_image_is_accepted_and_original_kept():
    data = mpo_bytes()
    assert Image.open(BytesIO(data)).format == "MPO"
    before = bytes(data)
    metadata = decode(data)
    assert (metadata.width, metadata.height) == (32, 24)
    assert metadata.sha256 == hashlib.sha256(before).digest() and data == before


def test_mpo_primary_image_limits_still_apply(monkeypatch):
    monkeypatch.setattr(validation, "MAX_ORIGINAL_PIXELS", 32 * 24 - 1)
    with pytest.raises(InvalidOriginal, match="image_too_large"):
        decode(mpo_bytes())


def test_truncated_mpo_is_rejected():
    data = mpo_bytes()
    with pytest.raises(InvalidOriginal):
        decode(data[: len(data) - 40])


def test_mpo_renders_previews_and_ocr_input_from_the_primary_image():
    from marathon_api.worker.bib_ocr import recognition_image
    from marathon_api.worker.previews import render_variants

    data = mpo_bytes(primary=(640, 480))
    variants = render_variants(data, "Synthetic Event")
    assert variants and all(Image.open(BytesIO(v.data)).format == "JPEG" for v in variants)
    assert Image.open(BytesIO(recognition_image(data))).format == "JPEG"
