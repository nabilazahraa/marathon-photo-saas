"""Isolated DetectText transport. No client construction or AWS calls at import time."""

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


class Recognition(Protocol):
    def detect(self, image: bytes) -> tuple[Detection, ...]: ...


class RekognitionRecognition:
    """Injected regional SDK client; only DetectText is reachable through this port."""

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
