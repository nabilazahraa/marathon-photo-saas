"""P3-008 v1 derivatives: private bytes, immutable content keys, fenced insert-only rows."""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field
from io import BytesIO
from uuid import UUID
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont, ImageOps
from sqlalchemy import text
from sqlalchemy.orm import Session

from marathon_api.database import WorkerDatabase
from marathon_api.storage import Namespace, ObjectStorage, _validate_key
from marathon_api.worker.contracts import Job
from marathon_api.worker.originals import OriginalStore
from marathon_api.worker.photo_purge import photo_deleted
from marathon_api.worker.runtime import ApplyResult
from marathon_api.worker.validation import InvalidOriginal, validate_original

WATERMARK_VERSION = 1
KINDS = {"thumbnail": (500, Namespace.THUMBNAILS), "watermarked_preview": (960, Namespace.PREVIEWS)}


@dataclass(frozen=True, repr=False)
class Variant:
    kind: str
    data: bytes = field(repr=False)
    width: int
    height: int


def _watermark(image: Image.Image, event_name: str) -> Image.Image:
    # Pillow's embedded font makes v1 reproducible without host font discovery.
    # Unsupported glyphs fail closed, rather than silently watermarking with tofu.
    name = " ".join(event_name.split())
    if not name or len(name) > 500:
        raise ValueError("watermark_name_unavailable")
    font = ImageFont.load_default(size=20)
    missing = font.getmask(chr(0x10FFFF))
    for char in name:
        glyph = font.getmask(char)
        if not char.isspace() and glyph.size == missing.size and bytes(glyph) == bytes(missing):
            raise ValueError("watermark_font_unavailable")
    lines: list[str] = []
    line = ""
    for char in name:
        if font.getlength(line + char) > 280 and line:
            split = line.rfind(" ")
            if split > 0:
                lines.append(line[:split])
                line = line[split + 1 :]
            else:
                lines.append(line)
                line = ""
        line += char
    lines.append(line)
    tile = Image.new("RGBA", (340, max(80, 28 * len(lines) + 40)))
    draw = ImageDraw.Draw(tile)
    draw.multiline_text(
        (25, 20),
        "\n".join(lines),
        font=font,
        fill=(255, 255, 255, 115),
        stroke_width=1,
        stroke_fill=(0, 0, 0, 95),
        spacing=8,
    )
    tile = tile.rotate(25, resample=Image.Resampling.BICUBIC, expand=True)
    overlay = Image.new("RGBA", image.size)
    for y in range(-tile.height // 2, image.height, tile.height):
        for x in range(-tile.width // 2, image.width, tile.width):
            overlay.alpha_composite(tile, (x, y))
    return Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")


def render_variants(data: bytes, event_name: str) -> tuple[Variant, ...]:
    # Shared validation enforces full JPEG decode, EOI, compressed/pixel limits.
    validate_original(data, event_timezone=ZoneInfo("UTC"))
    try:
        with Image.open(BytesIO(data)) as source:
            display_size = source.size
            if source.getexif().get(274) in {5, 6, 7, 8}:
                display_size = (source.height, source.width)
            # Validation fully decoded the original already. JPEG draft decoding
            # now bounds render-time copies, rather than copying 80M pixels.
            ratio = min(1.0, 1920 / max(source.size))
            source.draft(
                "RGB", (max(1, round(source.width * ratio)), max(1, round(source.height * ratio)))
            )
            oriented = ImageOps.exif_transpose(source)
            clean = Image.new("RGB", oriented.size)
            clean.paste(oriented.convert("RGB"))
        variants = []
        for kind, (edge, _) in KINDS.items():
            scale = edge / max(display_size)
            size = (max(1, round(display_size[0] * scale)), max(1, round(display_size[1] * scale)))
            resized = clean.resize(size, Image.Resampling.LANCZOS)
            marked = _watermark(resized, event_name)
            output = BytesIO()
            # Fresh image has no EXIF, GPS, XMP, ICC, comments, or source info.
            marked.save(output, format="JPEG", quality=85, optimize=True)
            variants.append(Variant(kind, output.getvalue(), *size))
        return tuple(variants)
    except (OSError, SyntaxError):
        raise InvalidOriginal() from None


def variant_key(org: UUID, event: UUID, photo: UUID, variant: Variant) -> str:
    # Hash both the server identity and exact output. Replayed/stale workers can
    # only PUT identical bytes at a shared key; different results get different keys.
    digest = hashlib.sha256(photo.bytes + variant.data).hexdigest()[:32]
    return f"{KINDS[variant.kind][1]}/{org}/{event}/{digest}.jpg"


def valid_variant(
    key: str, org: UUID, event: UUID, kind: str, width: int, height: int, version: int
) -> bool:
    try:
        return (
            kind in KINDS
            and version == WATERMARK_VERSION
            and min(width, height) > 0
            and max(width, height) == KINDS[kind][0]
            and _validate_key(key, org, event) == KINDS[kind][1]
        )
    except ValueError:
        return False


_PHOTO = """SELECT p.original_object_key,p.original_sha256,e.name
    FROM marathon.photos p JOIN marathon.events e
    ON (e.organization_id,e.id)=(p.organization_id,p.event_id)
    WHERE p.organization_id=:org AND p.event_id=:event AND p.id=:photo"""


class PreviewProcessor:
    def __init__(
        self,
        database: WorkerDatabase,
        originals: Callable[[UUID, UUID], OriginalStore],
        variants: Callable[[UUID, UUID], ObjectStorage],
    ):
        self.database = database
        self.originals = originals
        self.variants = variants

    def prepare(self, job: Job) -> ApplyResult:
        if job.job_kind != "preview" or job.processing_version < 1:
            raise ValueError("invalid_preview_job")
        org, event = job.message.organization_id, job.message.event_id
        params = dict(org=org, event=event, photo=job.photo_id)
        with self.database.tenant(org) as session:
            row = session.execute(text(_PHOTO), params).mappings().one_or_none()
            if row is None:
                raise ValueError("photo_unavailable")
            if photo_deleted(session, org, event, job.photo_id):
                # P3-021: a tombstoned photo gets no derivatives. A job prepared before
                # the deletion still records its variants in apply, so the purge can
                # find and remove every object it PUT (the purge waits for it).
                return lambda session: None
            key, checksum, name = (
                row["original_object_key"],
                bytes(row["original_sha256"]),
                row["name"],
            )
        data, _ = self.originals(org, event).read(key)
        if hashlib.sha256(data).digest() != checksum:
            raise ValueError("original_changed")
        generated = render_variants(data, name)
        keys = [variant_key(org, event, job.photo_id, variant) for variant in generated]
        # P3-021: commit every intended key before any upload, so a later purge of a
        # deleted photo removes each copy even if this attempt never records its result.
        with self.database.tenant(org) as session:
            for key_to_put in keys:
                session.execute(
                    text("""INSERT INTO marathon.photo_variant_uploads
                    (organization_id,event_id,photo_id,object_key)
                    VALUES (:org,:event,:photo,:key) ON CONFLICT DO NOTHING"""),
                    {**params, "key": key_to_put},
                )
        storage = self.variants(org, event)
        for variant, key_to_put in zip(generated, keys, strict=True):
            storage.put(key_to_put, variant.data)

        def apply(session: Session) -> None:
            # Runtime already fences/locks the job. Lock the photo as well to
            # serialize different processing versions and protect its identity.
            current = (
                session.execute(text(_PHOTO + " FOR UPDATE OF p"), params).mappings().one_or_none()
            )
            if (
                current is None
                or current["original_object_key"] != key
                or bytes(current["original_sha256"]) != checksum
                or current["name"] != name
            ):
                raise ValueError("preview_source_changed")
            for variant in generated:
                session.execute(
                    text("""INSERT INTO marathon.photo_variants
                    (organization_id,event_id,photo_id,variant_kind,private_object_key,
                     width_px,height_px,watermark_version)
                    VALUES (:org,:event,:photo,:kind,:key,:width,:height,1)
                    ON CONFLICT (organization_id,event_id,photo_id,variant_kind) DO NOTHING"""),
                    {
                        **params,
                        "kind": variant.kind,
                        "key": variant_key(org, event, job.photo_id, variant),
                        "width": variant.width,
                        "height": variant.height,
                    },
                )
            rows = (
                session.execute(
                    text("""SELECT variant_kind,private_object_key,width_px,
                height_px,watermark_version FROM marathon.photo_variants
                WHERE organization_id=:org AND event_id=:event AND photo_id=:photo"""),
                    params,
                )
                .mappings()
                .all()
            )
            if len(rows) != 2 or not all(
                valid_variant(
                    r["private_object_key"],
                    org,
                    event,
                    r["variant_kind"],
                    r["width_px"],
                    r["height_px"],
                    r["watermark_version"],
                )
                for r in rows
            ):
                raise ValueError("existing_variant_unavailable")
            # Photo processing/publication remains owned by the whole pipeline;
            # finishing preview must not claim OCR has completed or publish a photo.

        return apply
