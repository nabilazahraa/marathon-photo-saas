"""Byte-exact JPEG validation, independent of filenames and client MIME/hash claims."""

import hashlib
import re
import warnings
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, timezone
from io import BytesIO
from zoneinfo import ZoneInfo

from PIL import Image

from marathon_api.storage import _redact_storage_logs

MAX_ORIGINAL_BYTES = 50 * 1024 * 1024
# Bound decoded memory as well as compressed bytes. No process-global Pillow changes.
# P3-007 M1: 80 MP progressive decodes peaked near 857 MB (RGB) and 1008 MB (CMYK) in
# the P3-008 measurement, too close to the 1024 MB worker. 40 MP halves that peak.
MAX_ORIGINAL_PIXELS = 40_000_000
# Progressive decode cost grows with scan count, which libjpeg does not bound. Encoders
# emit about 10 scans (mozjpeg rarely more than 20); far more indicates a crafted file.
MAX_JPEG_SCANS = 64
ALLOWED_MODES = frozenset({"L", "RGB", "CMYK"})


class InvalidOriginal(ValueError):
    """Only a fixed, non-sensitive code crosses the rejection boundary."""

    def __init__(self, code: str = "invalid_image") -> None:
        if code not in {"invalid_image", "unsupported_format", "image_too_large"}:
            code = "invalid_image"
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class ImageMetadata:
    sha256: bytes = field(repr=False)
    byte_size: int
    width: int
    height: int
    captured_at: datetime | None = field(repr=False)


def _capture_time(image: Image.Image, event_timezone: ZoneInfo) -> datetime | None:
    """OffsetTimeOriginal wins; otherwise interpret camera time in the event zone.

    Missing/bad EXIF is optional metadata. Ambiguous/nonexistent local times are
    omitted rather than fabricating an instant. Never retain other EXIF or GPS.
    """
    try:
        exif = image.getexif()
        values = dict(exif)
        if 34665 in exif:
            values.update(exif.get_ifd(34665))
        for date_tag, offset_tag, subsecond_tag in (
            (36867, 36881, 37521),
            (36868, 36882, 37522),
            (306, 36880, 37520),
        ):
            value = values.get(date_tag)
            if not isinstance(value, str):
                continue
            try:
                local = datetime.strptime(value.strip("\x00 "), "%Y:%m:%d %H:%M:%S")
                subsecond = values.get(subsecond_tag)
                if isinstance(subsecond, str) and re.fullmatch(r"[0-9]{1,9}", subsecond):
                    local = local.replace(microsecond=int(subsecond[:6].ljust(6, "0")))
                offset = values.get(offset_tag)
                if offset is not None:
                    if not isinstance(offset, str) or not re.fullmatch(
                        r"[+-](?:0[0-9]|1[0-4]):[0-5][0-9]", offset
                    ):
                        return None
                    minutes = int(offset[1:3]) * 60 + int(offset[4:6])
                    if minutes > 14 * 60:
                        return None
                    zone = timezone(timedelta(minutes=minutes if offset[0] == "+" else -minutes))
                    return local.replace(tzinfo=zone).astimezone(UTC)
                first = local.replace(tzinfo=event_timezone, fold=0)
                second = local.replace(tzinfo=event_timezone, fold=1)
                if first.utcoffset() != second.utcoffset():
                    return None
                instant = first.astimezone(UTC)
                if instant.astimezone(event_timezone).replace(tzinfo=None) != local:
                    return None
                return instant
            except (ValueError, OverflowError):
                continue
    except (OSError, ValueError, TypeError, KeyError, SyntaxError, OverflowError):
        pass
    return None


# Linear scanners: no per-byte Python loops and no backtracking quantifier on 0xFF runs.
_FILL = re.compile(rb"\xff*")
# A marker inside entropy-coded data: 0xFF followed by anything but stuffing, fill or RSTn.
_ENTROPY_END = re.compile(rb"\xff[^\x00\xd0-\xd7\xff]")
# Real files carry tens of header segments; a flood of tiny ones only costs CPU.
MAX_JPEG_SEGMENTS = 4096
ACCEPTED_FORMATS = frozenset({"JPEG", "MPO"})


def _scan_count(data: bytes, limit: int) -> int:
    """Count SOS markers by walking JPEG segments, stopping once the limit is exceeded.

    Runs before any pixel decode. Like libjpeg, stray bytes between segments are
    skipped to the next 0xFF. The full decode below remains the authority on
    everything else.
    """
    if not data.startswith(b"\xff\xd8"):
        raise InvalidOriginal()
    position, scans, segments, size = 2, 0, 0, len(data)
    while True:
        start = data.find(b"\xff", position)
        if start < 0:
            raise InvalidOriginal()
        position = _FILL.match(data, start).end()  # type: ignore[union-attr]
        if position >= size:
            raise InvalidOriginal()
        marker = data[position]
        position += 1
        if marker == 0xD9:
            return scans
        segments += 1
        if segments > MAX_JPEG_SEGMENTS:
            raise InvalidOriginal("image_too_large")
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            continue
        # libjpeg discards FF00 between segments and keeps scanning inside what we would
        # skip as its "length", so treating it as a segment could hide scans (PR #36).
        if marker == 0x00:
            raise InvalidOriginal()
        if position + 2 > size:
            raise InvalidOriginal()
        length = int.from_bytes(data[position : position + 2], "big")
        if length < 2:
            raise InvalidOriginal()
        position += length
        if marker != 0xDA:
            continue
        scans += 1
        if scans > limit:
            return scans
        found = _ENTROPY_END.search(data, position)
        if found is None:
            raise InvalidOriginal()
        position = found.start()


def validate_original(data: bytes, *, event_timezone: ZoneInfo) -> ImageMetadata:
    """Fully decode JPEG bytes, keep originals unchanged, compute SHA-256 ourselves."""
    if not data:
        raise InvalidOriginal()
    if len(data) > MAX_ORIGINAL_BYTES:
        raise InvalidOriginal("image_too_large")
    _redact_storage_logs()
    error = "invalid_image"
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            with Image.open(BytesIO(data)) as image:
                # MPO (multi-picture JPEG, e.g. stereo or depth cameras) is a baseline JPEG
                # primary image followed by extra frames. Only the primary image is checked,
                # decoded and rendered; the original bytes stay unchanged.
                if image.format not in ACCEPTED_FORMATS:
                    raise InvalidOriginal("unsupported_format")
                if image.width * image.height > MAX_ORIGINAL_PIXELS:
                    raise InvalidOriginal("image_too_large")
                # Header-only checks; nothing below decodes pixels before they pass.
                if image.mode not in ALLOWED_MODES:
                    raise InvalidOriginal("unsupported_format")
                if _scan_count(data, MAX_JPEG_SCANS) > MAX_JPEG_SCANS:
                    raise InvalidOriginal("image_too_large")
                # verify() checks the container; load() below actually decodes the pixels.
                image.verify()
            # Explicit EOI also rejects truncation when a foreign library has enabled
            # Pillow's process-global LOAD_TRUNCATED_IMAGES flag.
            if not data.rstrip(b"\x00\t\r\n ").endswith(b"\xff\xd9"):
                raise InvalidOriginal()
            with Image.open(BytesIO(data)) as image:
                image.load()
                captured_at = _capture_time(image, event_timezone)
                return ImageMetadata(
                    hashlib.sha256(data).digest(), len(data), image.width, image.height, captured_at
                )
    except InvalidOriginal as exc:
        error = exc.code
    except (Image.DecompressionBombWarning, Image.DecompressionBombError):
        error = "image_too_large"
    except (OSError, ValueError, SyntaxError, Warning):
        pass
    # Raise outside the handler: private decoder diagnostics never become context.
    raise InvalidOriginal(error)
