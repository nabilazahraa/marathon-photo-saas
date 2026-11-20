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
MAX_ORIGINAL_PIXELS = 80_000_000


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
                if image.format != "JPEG":
                    raise InvalidOriginal("unsupported_format")
                if image.width * image.height > MAX_ORIGINAL_PIXELS:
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
