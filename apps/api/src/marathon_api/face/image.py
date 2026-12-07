"""Selfie normalisation in memory. The selfie is never written to storage or logged."""

from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_SELFIE_BYTES = 4 * 1024 * 1024
MAX_SELFIE_PIXELS = 12_000_000
_EDGE = 1920


class InvalidSelfie(ValueError):
    def __init__(self) -> None:
        super().__init__("invalid_selfie")


def normalize_selfie(content_type: str, data: bytes) -> bytes:
    """Decode a JPEG or PNG, apply orientation, drop metadata, return a JPEG."""
    formats = {"image/jpeg": "JPEG", "image/png": "PNG"}
    expected = formats.get(content_type)
    if expected is None or not isinstance(data, bytes) or not 0 < len(data) <= MAX_SELFIE_BYTES:
        raise InvalidSelfie()
    try:
        with Image.open(BytesIO(data), formats=[expected]) as source:
            if source.width * source.height > MAX_SELFIE_PIXELS:
                raise InvalidSelfie()
            source.draft("RGB", (_EDGE * 2, _EDGE * 2))
            oriented = ImageOps.exif_transpose(source)
            clean = Image.new("RGB", oriented.size)
            clean.paste(oriented.convert("RGB"))
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise InvalidSelfie() from None
    if min(clean.size) < 80:
        raise InvalidSelfie()
    clean.thumbnail((_EDGE, _EDGE), Image.Resampling.LANCZOS)
    output = BytesIO()
    clean.save(output, "JPEG", quality=90, optimize=True)
    return output.getvalue()
