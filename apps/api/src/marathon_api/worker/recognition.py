"""Isolated DetectText and person-detection transport. No client construction or AWS calls
at import time."""

import json
import math
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Protocol

from marathon_api.storage import _redact_storage_logs

MAX_IMAGE_BYTES = 5 * 1024 * 1024


class RecognitionError(RuntimeError):
    def __init__(self) -> None:
        super().__init__("recognition_unavailable")


@dataclass(frozen=True, repr=False)
class Detection:
    # Canonical JSON includes the complete provider TextDetection and model version.
    # Keeping a string makes the snapshot immutable even across processor threads.
    payload: str

    @property
    def raw(self) -> dict[str, Any]:
        return dict(json.loads(self.payload)["detection"])

    @property
    def text(self) -> str:
        return str(self.raw["DetectedText"])

    @property
    def confidence(self) -> Decimal:
        return Decimal(str(self.raw["Confidence"])).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )


def parse_detections(response: Any) -> tuple[Detection, ...]:
    """Validate bounded provider output before any database write; never echo it."""
    try:
        items = response["TextDetections"]
        model = response.get("TextModelVersion")
        if not isinstance(items, list) or len(items) > 200:
            raise ValueError
        if model is not None and (not isinstance(model, str) or len(model) > 100):
            raise ValueError
        result = []
        for item in items:
            raw = item["DetectedText"]
            if not isinstance(raw, str) or not raw.strip() or len(raw) > 4096 or "\x00" in raw:
                raise ValueError
            if item["Type"] not in {"WORD", "LINE"}:
                raise ValueError
            if type(item["Id"]) is not int or item["Id"] < 0:
                raise ValueError
            if item.get("ParentId") is not None and (
                type(item["ParentId"]) is not int or item["ParentId"] < 0
            ):
                raise ValueError
            confidence = item["Confidence"]
            if type(confidence) not in (int, float) or not math.isfinite(confidence):
                raise ValueError
            if not 0 <= confidence <= 100:
                raise ValueError
            geometry = item["Geometry"]
            box = geometry["BoundingBox"]
            points = geometry.get("Polygon", [])
            if not isinstance(points, list) or len(points) > 20:
                raise ValueError
            values = [box[k] for k in ("Left", "Top", "Width", "Height")]
            values += [p[k] for p in points for k in ("X", "Y")]
            if any(type(n) not in (int, float) or not math.isfinite(n) for n in values):
                raise ValueError
            # AWS permits coordinates outside the image for edge detections.
            # Preserve them verbatim; only dimensions must be nonnegative.
            if box["Width"] < 0 or box["Height"] < 0:
                raise ValueError
            payload = json.dumps(
                {"detection": item, "model_version": model},
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
            if len(payload) > 16384:
                raise ValueError
            result.append(Detection(payload))
        return tuple(result)
    except (KeyError, TypeError, ValueError, OverflowError):
        raise RecognitionError() from None


@dataclass(frozen=True)
class Box:
    """A normalized region of the image (fractions of its width and height)."""

    left: float
    top: float
    width: float
    height: float

    @property
    def right(self) -> float:
        return self.left + self.width

    @property
    def bottom(self) -> float:
        return self.top + self.height


MAX_PEOPLE = 100
# P4-012 bib-on-a-runner geometry (security review of a3339c0, finding M2). A person box is a
# loose rectangle that also takes in background beside and behind the person, so text must be
# wholly inside it, centred in the torso band (where a bib is pinned, not by the head or feet),
# and small relative to the person (not a banner the person stands in front of). Person
# instances below MIN_PERSON_CONFIDENCE are ignored. Anything that fails waits for staff.
MIN_PERSON_CONFIDENCE = 80.0
TORSO_TOP, TORSO_BOTTOM = 0.15, 0.85
MAX_TEXT_HEIGHT = 0.3
MAX_TEXT_WIDTH = 0.9
# A person box well outside the image is anomalous provider output: refuse the whole response
# (no placements; the photo's bib matches wait for staff) rather than trust it (finding L3).
EDGE_TOLERANCE = 0.1


def _box(raw: Any) -> Box:
    values = [raw[k] for k in ("Left", "Top", "Width", "Height")]
    if any(type(n) not in (int, float) or not math.isfinite(n) for n in values):
        raise ValueError
    if values[2] < 0 or values[3] < 0:
        raise ValueError
    return Box(*(float(n) for n in values))


def text_box(detection: Detection) -> Box:
    return _box(detection.raw["Geometry"]["BoundingBox"])


def _person(instance: Any) -> Box | None:
    box = _box(instance["BoundingBox"])
    confidence = instance.get("Confidence")
    if type(confidence) not in (int, float) or not math.isfinite(confidence):
        raise ValueError
    # An unconfident instance is ignored before the bounds check, so one odd low-confidence
    # box cannot refuse the photo's whole person detection (delta review I1).
    if confidence < MIN_PERSON_CONFIDENCE or box.width == 0 or box.height == 0:
        return None
    low, high = -EDGE_TOLERANCE, 1 + EDGE_TOLERANCE
    if not (low <= box.left and low <= box.top and box.right <= high and box.bottom <= high):
        raise ValueError
    return box


def parse_people(response: Any) -> tuple[Box, ...]:
    """Confident person instances from DetectLabels; validated and bounded, never echoed."""
    try:
        labels = response["Labels"]
        if not isinstance(labels, list) or len(labels) > 1000:
            raise ValueError
        people: list[Box] = []
        for label in labels:
            if label.get("Name") != "Person":
                continue
            instances = label.get("Instances", [])
            if not isinstance(instances, list) or len(instances) > MAX_PEOPLE:
                raise ValueError
            people.extend(b for b in map(_person, instances) if b is not None)
        if len(people) > MAX_PEOPLE:
            raise ValueError
        return tuple(people)
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        raise RecognitionError() from None


def _on(person: Box, text: Box) -> bool:
    if not (
        person.left <= text.left
        and text.right <= person.right
        and person.top <= text.top
        and text.bottom <= person.bottom
    ):
        return False
    middle = (text.top + text.height / 2 - person.top) / person.height
    return (
        TORSO_TOP <= middle <= TORSO_BOTTOM
        and text.height <= MAX_TEXT_HEIGHT * person.height
        and text.width <= MAX_TEXT_WIDTH * person.width
    )


def on_person(detection: Detection, people: tuple[Box, ...]) -> bool:
    """P4-012: text worn on a detected person's torso (a bib on a runner), not a banner, sign
    or other background text, even one partly inside a person's loose box."""
    try:
        text = text_box(detection)
    except (KeyError, TypeError, ValueError):
        return False
    return any(_on(person, text) for person in people)


class Recognition(Protocol):
    def detect(self, image: bytes) -> tuple[Detection, ...]: ...

    def people(self, image: bytes) -> tuple[Box, ...]: ...


class RekognitionRecognition:
    """Injected regional SDK client; only DetectText and DetectLabels (Person instances) are
    reachable through this port."""

    def __init__(self, client: Any):
        self.client = client
        _redact_storage_logs()

    def detect(self, image: bytes) -> tuple[Detection, ...]:
        if not isinstance(image, bytes) or not 0 < len(image) <= MAX_IMAGE_BYTES:
            raise RecognitionError()
        failed = False
        try:
            response = self.client.detect_text(Image={"Bytes": image})
        except Exception:
            # Raise outside the handler so private SDK diagnostics are not chained.
            failed = True
        if failed:
            raise RecognitionError()
        return parse_detections(response)

    def people(self, image: bytes) -> tuple[Box, ...]:
        if not isinstance(image, bytes) or not 0 < len(image) <= MAX_IMAGE_BYTES:
            raise RecognitionError()
        failed = False
        try:
            response = self.client.detect_labels(
                Image={"Bytes": image},
                Features=["GENERAL_LABELS"],
                Settings={"GeneralLabels": {"LabelInclusionFilters": ["Person"]}},
            )
        except Exception:
            failed = True
        if failed:
            raise RecognitionError()
        return parse_people(response)
