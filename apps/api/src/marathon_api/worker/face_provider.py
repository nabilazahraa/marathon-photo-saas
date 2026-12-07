"""Face provider port (P4-003). No client construction or AWS calls at import time.

Collection lifecycle and IndexFaces serve event photo indexing (worker); index_selfie and
search_faces serve the participant API (P4-003 step 2), which calls them only after its
consent, enrollment and session checks. Provider identifiers, collection names and similarity data
never leave through exceptions or logs: every failure is one fixed code, raised outside
the SDK handler so private diagnostics are not chained.
"""

import math
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Protocol
from uuid import UUID

from marathon_api.storage import _redact_storage_logs

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_FACES_PER_PHOTO = 100
MAX_DELETE_BATCH = 4096
_FACE_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_COLLECTION = re.compile(r"^marathon-[0-9a-f]{32}-[0-9a-f]{32}$")


class FaceProviderError(RuntimeError):
    def __init__(self) -> None:
        super().__init__("face_provider_unavailable")


def collection_id(organization: UUID, event: UUID) -> str:
    """Deterministic per-event collection; tenant and event are part of the name."""
    if type(organization) is not UUID or type(event) is not UUID:
        raise FaceProviderError()
    return f"marathon-{organization.hex}-{event.hex}"


def valid_collection(value: object) -> bool:
    return isinstance(value, str) and _COLLECTION.fullmatch(value) is not None


def valid_face_id(value: object) -> bool:
    return isinstance(value, str) and _FACE_ID.fullmatch(value) is not None


@dataclass(frozen=True, repr=False)
class IndexedFace:
    face_id: str
    box: tuple[float, float, float, float]
    confidence: Decimal

    def bounding_box(self) -> dict[str, float]:
        return dict(zip(("Left", "Top", "Width", "Height"), self.box, strict=True))


class FaceProvider(Protocol):
    def ensure_collection(self, collection: str) -> None: ...

    def index_faces(
        self, collection: str, image: bytes, external_image_id: str
    ) -> tuple[IndexedFace, ...]: ...

    def delete_faces(self, collection: str, face_ids: tuple[str, ...]) -> frozenset[str]:
        """Return only the ids the provider confirmed deleted (or already absent)."""
        ...

    def delete_collection(self, collection: str) -> None:
        """Return only once the provider confirms the collection is gone."""
        ...


class SelfieRejected(ValueError):
    """The selfie holds no usable face or more than one (fixed code, nothing echoed)."""

    def __init__(self) -> None:
        super().__init__("selfie_face_required")


@dataclass(frozen=True, repr=False)
class FaceMatch:
    face_id: str
    similarity: Decimal


class SelfieProvider(Protocol):
    def index_selfie(self, collection: str, image: bytes, external_image_id: str) -> str:
        """Index exactly one face; return its id. Raise SelfieRejected otherwise."""
        ...

    def search_faces(
        self, collection: str, face_id: str, threshold: Decimal
    ) -> tuple[FaceMatch, ...]:
        """Faces at or above the threshold, excluding the query face itself."""
        ...

    def delete_faces(self, collection: str, face_ids: tuple[str, ...]) -> frozenset[str]: ...


MAX_SEARCH_MATCHES = 4096
_ENROLLMENT_IMAGE_ID = re.compile(r"^enrollment-[0-9a-f]{32}$")


def parse_face_matches(response: Any, query: str, threshold: Decimal) -> tuple[FaceMatch, ...]:
    """Validate bounded SearchFaces output; drop anything below the threshold."""
    try:
        records = response["FaceMatches"]
        if not isinstance(records, list) or len(records) > MAX_SEARCH_MATCHES:
            raise ValueError
        best: dict[str, Decimal] = {}
        for record in records:
            similarity = record["Similarity"]
            face_id = record["Face"]["FaceId"]
            if type(similarity) not in (int, float) or not 0 <= similarity <= 100:
                raise ValueError
            if not valid_face_id(face_id):
                raise ValueError
            value = Decimal(str(similarity)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if face_id != query and value >= threshold:
                best[face_id] = max(value, best.get(face_id, value))
        return tuple(FaceMatch(f, s) for f, s in sorted(best.items()))
    except (KeyError, TypeError, ValueError, OverflowError, ArithmeticError):
        raise FaceProviderError() from None


def parse_indexed_faces(response: Any) -> tuple[IndexedFace, ...]:
    """Validate bounded provider output before any database write; never echo it."""
    try:
        records = response["FaceRecords"]
        if not isinstance(records, list) or len(records) > MAX_FACES_PER_PHOTO:
            raise ValueError
        faces = []
        for record in records:
            face = record["Face"]
            face_id = face["FaceId"]
            if not valid_face_id(face_id):
                raise ValueError
            box = face["BoundingBox"]
            values = tuple(box[k] for k in ("Left", "Top", "Width", "Height"))
            if any(type(v) not in (int, float) or not math.isfinite(v) for v in values):
                raise ValueError
            if values[2] < 0 or values[3] < 0:
                raise ValueError
            confidence = face["Confidence"]
            if type(confidence) not in (int, float) or not 0 <= confidence <= 100:
                raise ValueError
            faces.append(
                IndexedFace(
                    face_id,
                    tuple(float(v) for v in values),  # type: ignore[arg-type]
                    Decimal(str(confidence)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                )
            )
        if len({f.face_id for f in faces}) != len(faces):
            raise ValueError
        return tuple(faces)
    except (KeyError, TypeError, ValueError, OverflowError, ArithmeticError):
        raise FaceProviderError() from None


def _error_code(exc: Exception) -> str | None:
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        code = response.get("Error", {}).get("Code")
        return code if isinstance(code, str) else None
    return None


class RekognitionFaceProvider:
    """Injected regional SDK client. Callers set timeouts below the worker lease."""

    def __init__(self, client: Any):
        self.client = client
        _redact_storage_logs()

    def ensure_collection(self, collection: str) -> None:
        if not valid_collection(collection):
            raise FaceProviderError()
        failed = False
        try:
            self.client.create_collection(CollectionId=collection)
        except Exception as exc:
            failed = _error_code(exc) != "ResourceAlreadyExistsException"
        if failed:
            raise FaceProviderError()

    def index_faces(
        self, collection: str, image: bytes, external_image_id: str
    ) -> tuple[IndexedFace, ...]:
        if (
            not valid_collection(collection)
            or not isinstance(image, bytes)
            or not 0 < len(image) <= MAX_IMAGE_BYTES
            or not re.fullmatch(r"[0-9a-f]{32}", external_image_id)
        ):
            raise FaceProviderError()
        failed = False
        try:
            response = self.client.index_faces(
                CollectionId=collection,
                Image={"Bytes": image},
                ExternalImageId=external_image_id,
                DetectionAttributes=["DEFAULT"],
                MaxFaces=MAX_FACES_PER_PHOTO,
                QualityFilter="AUTO",
            )
        except Exception:
            failed = True
        if failed:
            raise FaceProviderError()
        return parse_indexed_faces(response)

    def delete_faces(self, collection: str, face_ids: tuple[str, ...]) -> frozenset[str]:
        if (
            not valid_collection(collection)
            or type(face_ids) is not tuple
            or not 0 < len(face_ids) <= MAX_DELETE_BATCH
            or not all(valid_face_id(f) for f in face_ids)
        ):
            raise FaceProviderError()
        failed = absent = False
        try:
            response = self.client.delete_faces(CollectionId=collection, FaceIds=list(face_ids))
        except Exception as exc:
            # A missing collection holds no faces: deletion is confirmed by absence.
            absent = _error_code(exc) == "ResourceNotFoundException"
            failed = not absent
        if failed:
            raise FaceProviderError()
        if absent:
            return frozenset(face_ids)
        deleted = response.get("DeletedFaces", []) if isinstance(response, dict) else None
        failed_items = (
            response.get("UnsuccessfulFaceDeletions", []) if isinstance(response, dict) else None
        )
        if not isinstance(deleted, list) or not isinstance(failed_items, list):
            raise FaceProviderError()
        confirmed = {d for d in deleted if isinstance(d, str)}
        # A face the provider reports as not found is confirmed absent (review F5);
        # any other reason (for example still associated to a user) stays pending.
        for item in failed_items:
            reasons = item.get("Reasons") if isinstance(item, dict) else None
            if isinstance(reasons, list) and reasons == ["FACE_NOT_FOUND"]:
                face = item.get("FaceId")
                if isinstance(face, str):
                    confirmed.add(face)
        return frozenset(face_ids) & frozenset(confirmed)

    def delete_collection(self, collection: str) -> None:
        if not valid_collection(collection):
            raise FaceProviderError()
        failed = False
        try:
            response = self.client.delete_collection(CollectionId=collection)
            failed = not isinstance(response, dict) or response.get("StatusCode") != 200
        except Exception as exc:
            failed = _error_code(exc) != "ResourceNotFoundException"
        if failed:
            raise FaceProviderError()

    def index_selfie(self, collection: str, image: bytes, external_image_id: str) -> str:
        """IndexFaces with MaxFaces=1; a second face in the picture rejects the selfie."""
        if (
            not valid_collection(collection)
            or not isinstance(image, bytes)
            or not 0 < len(image) <= MAX_IMAGE_BYTES
            or not _ENROLLMENT_IMAGE_ID.fullmatch(external_image_id)
        ):
            raise FaceProviderError()
        failed = False
        try:
            response = self.client.index_faces(
                CollectionId=collection,
                Image={"Bytes": image},
                ExternalImageId=external_image_id,
                DetectionAttributes=["DEFAULT"],
                MaxFaces=1,
                QualityFilter="AUTO",
            )
        except Exception:
            failed = True
        if failed:
            raise FaceProviderError()
        faces = parse_indexed_faces(response)
        unindexed = response.get("UnindexedFaces", []) if isinstance(response, dict) else None
        if not isinstance(unindexed, list):
            if faces:
                self.delete_faces(collection, tuple(f.face_id for f in faces))
            raise FaceProviderError()
        if len(faces) != 1 or unindexed:
            # No face, a low-quality face, or more than one face: never keep any of it.
            if faces:
                self.delete_faces(collection, tuple(f.face_id for f in faces))
            raise SelfieRejected()
        return faces[0].face_id

    def search_faces(
        self, collection: str, face_id: str, threshold: Decimal
    ) -> tuple[FaceMatch, ...]:
        if (
            not valid_collection(collection)
            or not valid_face_id(face_id)
            or not isinstance(threshold, Decimal)
            or not Decimal(50) <= threshold <= Decimal(100)
        ):
            raise FaceProviderError()
        failed = False
        try:
            response = self.client.search_faces(
                CollectionId=collection,
                FaceId=face_id,
                FaceMatchThreshold=float(threshold),
                MaxFaces=MAX_SEARCH_MATCHES,
            )
        except Exception:
            failed = True
        if failed:
            raise FaceProviderError()
        return parse_face_matches(response, face_id, threshold)
