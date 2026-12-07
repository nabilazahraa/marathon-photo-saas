"""Face threshold and search latency measurement (P4-003 acceptance).

Two operator tools; neither runs in tests or CI, and neither stores images or results in
the repository. Both need an explicit decision before use: the threshold run creates and
deletes a temporary Rekognition collection (an AWS change needing a recorded
``production_aws`` decision for the target account), and uses only a synthetic or
consenting test set held outside the repository.

Threshold (photo-level, as the gallery shows photos)::

    python -m marathon_api.face.measure threshold --manifest /path/outside/repo.json \
        --region eu-west-1 --max-fpr 0.001 --confirm-aws

The manifest maps people to one selfie and the photos they appear in, plus photos of
nobody in the set: ``{"people": {"p1": {"selfie": "...", "photos": ["..."]}},
"others": ["..."]}``. A (person, photo) pair is predicted positive when any face in the
photo matches the person's selfie at or above the threshold; the false-positive rate is
false positives over all pairs where the person is not in the photo. The report holds
counts and rates only.

Latency (NFR-PER-01, 5 second p95)::

    MARATHON_MEASURE_PARTICIPANT_SESSION=... python -m marathon_api.face.measure latency \
        --api https://api.example --origin https://web.example --runs 50

uses one consenting, enrolled test participant's session and reports p50/p95/max.
Searches are rate limited per registration; raise MARATHON_FACE_SEARCHES_PER_HOUR on the
development stack for the run.
"""

import argparse
import json
import math
import os
import sys
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

STEP = Decimal("0.5")
LOWEST = Decimal("50")


@dataclass(frozen=True)
class Pair:
    """One (person, photo) pair: whether the person is in the photo, and the best score."""

    same: bool
    best: Decimal | None


def rates(pairs: Sequence[Pair], threshold: Decimal) -> tuple[float, float]:
    """(false-positive rate, false-negative rate) at a threshold."""
    negatives = [p for p in pairs if not p.same]
    positives = [p for p in pairs if p.same]
    if not negatives or not positives:
        raise ValueError("measurement needs both matching and non-matching pairs")
    false_pos = sum(1 for p in negatives if p.best is not None and p.best >= threshold)
    false_neg = sum(1 for p in positives if p.best is None or p.best < threshold)
    return false_pos / len(negatives), false_neg / len(positives)


def choose_threshold(pairs: Sequence[Pair], max_fpr: float) -> dict[str, Any]:
    """Lowest threshold (0.5 steps from 50) whose false-positive rate is within max_fpr."""
    if not 0 <= max_fpr < 1:
        raise ValueError("max_fpr must be in [0, 1)")
    table = []
    chosen: Decimal | None = None
    value = LOWEST
    while value <= Decimal("99.5"):
        fpr, fnr = rates(pairs, value)
        table.append({"threshold": str(value), "fpr": fpr, "fnr": fnr})
        if chosen is None and fpr <= max_fpr:
            chosen = value
        value += STEP
    return {
        "pairs": len(pairs),
        "matching_pairs": sum(1 for p in pairs if p.same),
        "max_fpr": max_fpr,
        "threshold": None if chosen is None else str(chosen),
        "table": table,
    }


def percentile(samples: Iterable[float], q: float) -> float:
    """Nearest-rank percentile."""
    ordered = sorted(samples)
    if not ordered or not 0 < q <= 100:
        raise ValueError("percentile needs samples and 0 < q <= 100")
    return ordered[max(0, math.ceil(q / 100 * len(ordered)) - 1)]


# --- Operator commands (AWS / network; never run in tests) -------------------------------


def _threshold(args: argparse.Namespace) -> dict[str, Any]:
    if not args.confirm_aws:
        raise SystemExit("Refusing: pass --confirm-aws after recording a production_aws decision")
    import boto3  # type: ignore[import-untyped]

    from marathon_api.face.image import normalize_selfie
    from marathon_api.worker.face_provider import RekognitionFaceProvider, collection_id

    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    people: dict[str, dict[str, Any]] = manifest["people"]
    photos: dict[str, set[str]] = {}
    for person, entry in people.items():
        for photo in entry["photos"]:
            photos.setdefault(photo, set()).add(person)
    for photo in manifest.get("others", []):
        photos.setdefault(photo, set())
    client = boto3.client("rekognition", region_name=args.region)
    provider = RekognitionFaceProvider(client)
    collection = collection_id(uuid4(), uuid4())
    provider.ensure_collection(collection)
    try:
        face_photo: dict[str, str] = {}
        for index, photo in enumerate(sorted(photos)):
            image = normalize_selfie("image/jpeg", Path(photo).read_bytes())
            for face in provider.index_faces(collection, image, uuid4().hex):
                face_photo[face.face_id] = photo
            if index % 50 == 0:
                print(f"indexed {index + 1}/{len(photos)} photos", file=sys.stderr)
        pairs: list[Pair] = []
        for person, entry in sorted(people.items()):
            image = normalize_selfie("image/jpeg", Path(entry["selfie"]).read_bytes())
            query = provider.index_selfie(collection, image, f"enrollment-{uuid4().hex}")
            best: dict[str, Decimal] = {}
            for match in provider.search_faces(collection, query, LOWEST):
                photo = face_photo.get(match.face_id)
                if photo is not None:
                    best[photo] = max(match.similarity, best.get(photo, match.similarity))
            pairs.extend(
                Pair(person in members, best.get(photo)) for photo, members in photos.items()
            )
        return choose_threshold(pairs, args.max_fpr)
    finally:
        provider.delete_collection(collection)


def _latency(args: argparse.Namespace) -> dict[str, Any]:
    import httpx

    token = os.environ.get("MARATHON_MEASURE_PARTICIPANT_SESSION")
    if not token:
        raise SystemExit("Set MARATHON_MEASURE_PARTICIPANT_SESSION for the test participant")
    samples: list[float] = []
    statuses: dict[int, int] = {}
    with httpx.Client(base_url=args.api, timeout=30) as client:
        for _ in range(args.runs):
            started = time.monotonic()
            response = client.post(
                "/v1/participant/face-search/queries",
                headers={"Origin": args.origin, "Cookie": f"participant_session={token}"},
            )
            samples.append(time.monotonic() - started)
            statuses[response.status_code] = statuses.get(response.status_code, 0) + 1
    return {
        "runs": len(samples),
        "statuses": statuses,
        "p50_seconds": round(percentile(samples, 50), 3),
        "p95_seconds": round(percentile(samples, 95), 3),
        "max_seconds": round(max(samples), 3),
        "target_p95_seconds": 5.0,
    }


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m marathon_api.face.measure")
    commands = parser.add_subparsers(dest="command", required=True)
    threshold = commands.add_parser("threshold")
    threshold.add_argument("--manifest", required=True)
    threshold.add_argument("--region", required=True)
    threshold.add_argument("--max-fpr", type=float, default=0.001)
    threshold.add_argument("--confirm-aws", action="store_true")
    latency = commands.add_parser("latency")
    latency.add_argument("--api", required=True)
    latency.add_argument("--origin", required=True)
    latency.add_argument("--runs", type=int, default=50)
    args = parser.parse_args(argv)
    report = _threshold(args) if args.command == "threshold" else _latency(args)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
