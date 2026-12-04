"""P3-019 harness on synthetic images and labels only; AWS HTTP is forbidden."""

import importlib.util
import json
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from test_bib_ocr import SyntheticRekognition, detection
from test_previews import jpeg

from marathon_api.worker.bib_ocr import BibRules
from marathon_api.worker.recognition import parse_detections

_SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "bib_benchmark.py"
_spec = importlib.util.spec_from_file_location("bib_benchmark", _SCRIPT)
assert _spec and _spec.loader
bench = importlib.util.module_from_spec(_spec)
sys.modules["bib_benchmark"] = bench
_spec.loader.exec_module(bench)

RULES = dict(allowed_characters="0123456789", min_length=4, max_length=4, prefix=None)
ROSTER = ["0001", "0002", "0003", "0004", "1001"]


@pytest.fixture(autouse=True)
def no_live_aws(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("AWS HTTP forbidden in benchmark tests")

    monkeypatch.setattr("botocore.httpsession.URLLib3Session.send", deny)


def response(*texts, kind="WORD"):
    return dict(
        TextDetections=[detection(t, i, kind) for i, t in enumerate(texts)],
        TextModelVersion="synthetic-v1",
    )


# id -> (labels, synthetic DetectText texts)
CASES = {
    "exact": (["0001"], ["0001", "RUN", "SPONSOR"]),  # TP; sponsor text fails the rules
    "leading-zero": (["0002"], ["2"]),  # "2" never equals "0002": FN only
    "missed": (["0003"], []),  # FN
    "two-runners": (["0001", "0004"], ["0001", "0004", "0004"]),  # 2 TP, duplicate collapsed
    "wrong-runner": (["0003"], ["1001"]),  # roster bib not labeled: FP + FN
    "not-on-roster": (["0004"], ["0004", "9999"]),  # 9999 rule-accepted, not a candidate
    "padded-raw": (["0001"], [" 0001"]),  # raw text is not stripped, as in the worker
    "negative": ([], ["0002"]),  # unlabeled image with a FP
    "empty": ([], []),
}


@pytest.fixture
def dataset(tmp_path):
    images, responses = tmp_path / "images", tmp_path / "responses"
    images.mkdir()
    responses.mkdir()
    entries = []
    for name, (bibs, texts) in CASES.items():
        (images / f"{name}.jpg").write_bytes(jpeg((64, 48)))
        (responses / f"{name}.json").write_text(json.dumps(response(*texts)))
        entries.append(dict(id=name, path=f"{name}.jpg", bibs=bibs))
    manifest = dict(version=1, bib_rules=RULES, roster=ROSTER, images=entries)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest))
    return path, images, responses


def test_selection_mirrors_worker_rules():
    rules = BibRules(**RULES)
    detections = parse_detections(
        response("0001", "0001", "001", "0X01", "9999", " 0002", "1001", kind="LINE")
    )
    accepted, candidates = bench.select_bibs(detections, rules, frozenset(ROSTER))
    assert accepted == {"0001", "9999", "1001"}
    assert candidates == {"0001", "1001"}


def test_metrics_on_synthetic_cases(dataset):
    manifest_path, images, responses = dataset
    manifest = bench.load_manifest(json.loads(manifest_path.read_text()))
    result = bench.run(manifest, images, bench.RecordedResponses(responses))
    report = bench.build_report(
        result,
        provider="recorded-detect-text-responses",
        manifest_sha256="0" * 64,
        price_per_1000=Decimal("1.00"),
        approval_record=None,
        generated_at=datetime(2026, 12, 3, tzinfo=UTC),
    )
    c = report["roster_candidates"]
    # TP: exact, two-runners x2, not-on-roster = 4
    # FP: wrong-runner 1001, negative 0002 = 2
    # FN: leading-zero, missed, wrong-runner, padded-raw = 4
    assert (c["true_positives"], c["false_positives"], c["false_negatives"]) == (4, 2, 4)
    assert c["precision"] == round(4 / 6, 4) and c["recall"] == 0.5
    assert c["exact_image_rate"] == round(4 / 9, 4)  # exact, two-runners, not-on-roster, empty
    assert c["images_with_false_positive"] == 2
    assert c["unlabeled_images_with_false_positive"] == 1
    before = report["rule_accepted_before_roster"]
    assert before["false_positives"] == 3  # adds 9999, which the roster filter removes
    assert report["images"] == dict(total=9, scored=9, labeled=7, unlabeled=2, excluded_errors={})
    assert report["detections"]["duplicate_rule_accepted_detections_collapsed"] == 1
    assert report["cost"]["detect_text_calls"] == 9
    assert report["cost"]["calls_billed_in_this_run"] == 0
    assert report["cost"]["estimated_total_usd"] == "0.0090"
    assert report["cost"]["estimated_per_image_usd"] == "0.001000"
    assert report["status"] == "benchmark_candidate"


def test_errors_are_excluded_and_counted(dataset):
    manifest_path, images, responses = dataset
    (images / "missed.jpg").write_bytes(b"not a jpeg")
    (responses / "exact.json").write_text('{"TextDetections": "bad"}')
    (images / "empty.jpg").unlink()
    manifest = bench.load_manifest(json.loads(manifest_path.read_text()))
    result = bench.run(manifest, images, bench.RecordedResponses(responses))
    assert dict(result.errors) == dict(
        invalid_image=1, recognition_unavailable=1, image_unreadable=1
    )
    assert result.scored == 6 and result.calls == 7
    # missed (0003) and exact (0001) were labeled; empty was not.
    assert result.excluded_labeled_bibs == 2
    report = bench.build_report(
        result,
        provider="recorded-detect-text-responses",
        manifest_sha256="0" * 64,
        price_per_1000=None,
        approval_record=None,
        generated_at=datetime(2026, 12, 3, tzinfo=UTC),
    )
    c = report["roster_candidates"]
    tp = c["true_positives"]
    assert c["recall_counting_excluded_as_missed"] == round(tp / (tp + c["false_negatives"] + 2), 4)


def test_live_adapter_sends_one_bounded_detect_text_per_image(dataset):
    manifest_path, images, _ = dataset
    manifest = bench.load_manifest(json.loads(manifest_path.read_text()))
    sdk = SyntheticRekognition([detection("0001")])
    result = bench.run(manifest, images, bench.LiveDetectText(sdk))
    assert len(sdk.calls) == 9 == result.calls
    assert all(set(call) == {"Image"} and set(call["Image"]) == {"Bytes"} for call in sdk.calls)
    assert all(call["Image"]["Bytes"][:2] == b"\xff\xd8" for call in sdk.calls)


@pytest.mark.parametrize(
    "change,message",
    [
        (lambda m: m["images"][0].update(bibs=["7777"]), "not on the roster"),
        (lambda m: m["images"][0].update(path="../escape.jpg"), "inside the dataset root"),
        (lambda m: m["images"][0].update(path="/abs.jpg"), "inside the dataset root"),
        (lambda m: m["images"][1].update(id="exact"), "duplicated"),
        (lambda m: m["images"][0].update(bibs=["0001", "0001"]), "duplicates"),
        (lambda m: m["roster"].append("12"), "rules reject"),
        (lambda m: m.update(version=2), "version"),
        (lambda m: m["bib_rules"].update(extra=1), "four fields"),
        (lambda m: m["bib_rules"].pop("prefix"), "four fields"),
        (lambda m: m.update(version=True), "version"),
        (lambda m: m["images"][1].update(id="EXACT"), "duplicated"),
        (lambda m: m["images"][1].update(path="EXACT.jpg"), "path is duplicated"),
        (lambda m: m["images"][0].update(extra=1), "exactly"),
        (lambda m: m.update(images=[]), "entries"),
    ],
)
def test_manifest_validation_never_echoes_labels(dataset, change, message):
    data = json.loads(dataset[0].read_text())
    change(data)
    with pytest.raises(bench.ManifestError) as error:
        bench.load_manifest(data)
    assert message in str(error.value)
    assert not any(token in str(error.value) for token in ("7777", "escape", "abs.jpg", "0001"))


def test_cli_offline_report_is_aggregate_only(dataset, tmp_path):
    manifest_path, images, responses = dataset
    output = tmp_path / "out" / "report.json"
    argv = ["--manifest", str(manifest_path), "--dataset-root", str(images)]
    argv += ["--responses", str(responses), "--output", str(output)]
    assert bench.main(argv + ["--price-per-1000-usd", "1.5"]) == 0
    text = output.read_text()
    report = json.loads(text)
    assert report["approval_record"] is None and report["provider"].startswith("recorded")
    assert report["cost"]["estimated_total_usd"] == "0.0135"
    assert report["roster_candidates"]["excluded_labeled_bibs"] == 0
    for name in CASES:
        assert f'"{name}"' not in text and f"{name}.jpg" not in text
    for bib in ROSTER + ["9999", "SPONSOR"]:
        assert f'"{bib}"' not in text


def test_cli_live_requires_approval_and_region(dataset, tmp_path):
    manifest_path, images, _ = dataset
    base = ["--manifest", str(manifest_path), "--dataset-root", str(images), "--live"]
    base += ["--output", str(tmp_path / "r.json")]

    def forbidden(*args, **kwargs):
        raise AssertionError("client must not be built without approval")

    for extra in (
        [],
        ["--region", "us-east-1"],
        ["--approval-record", " "],
        ["--approval-record", "tasks/P3-019.yaml", "--region", " "],
        ["--approval-record", "x" * 300, "--region", "us-east-1"],
    ):
        with pytest.raises(SystemExit, match="--live needs"):
            bench.main(base + extra, client_factory=forbidden)
    sdk = SyntheticRekognition([detection("0001")])
    built = []

    def factory(service, region_name):
        built.append((service, region_name))
        return sdk

    argv = base + ["--region", "us-east-1", "--approval-record", "tasks/P3-019.yaml"]
    assert bench.main(argv, client_factory=factory) == 0
    assert built == [("rekognition", "us-east-1")]
    report = json.loads((tmp_path / "r.json").read_text())
    assert report["cost"]["calls_billed_in_this_run"] == 9
    assert report["approval_record"] == "tasks/P3-019.yaml"


def test_cli_refuses_private_inputs_inside_repository(dataset, tmp_path):
    manifest_path, images, responses = dataset
    inside = str(_SCRIPT.parent)
    for flag in ("--manifest", "--dataset-root", "--responses"):
        values = {
            "--manifest": str(manifest_path),
            "--dataset-root": str(images),
            "--responses": str(responses),
        }
        values[flag] = inside
        argv = [x for k, v in values.items() for x in (k, v)]
        with pytest.raises(SystemExit, match="outside the repository"):
            bench.main(argv + ["--output", str(tmp_path / "r.json")])


def _cli(dataset, tmp_path, *extra):
    manifest_path, images, responses = dataset
    argv = ["--manifest", str(manifest_path), "--dataset-root", str(images)]
    return argv + ["--responses", str(responses), "--output", str(tmp_path / "r.json"), *extra]


def test_live_client_is_not_built_before_manifest_validation(dataset, tmp_path):
    manifest_path, images, _ = dataset
    manifest_path.write_text(json.dumps({"version": 2}))

    def forbidden(*args, **kwargs):
        raise AssertionError("client built before manifest validation")

    argv = ["--manifest", str(manifest_path), "--dataset-root", str(images), "--live"]
    argv += ["--approval-record", "tasks/P3-019.yaml", "--region", "us-east-1"]
    with pytest.raises(SystemExit, match="manifest rejected"):
        bench.main(argv + ["--output", str(tmp_path / "r.json")], client_factory=forbidden)


@pytest.mark.parametrize("price", ["1e30", "abc", "-1", "NaN", "Infinity"])
def test_price_is_bounded_and_numeric(dataset, tmp_path, price):
    with pytest.raises(SystemExit):
        bench.main(_cli(dataset, tmp_path, "--price-per-1000-usd", price))


def test_missing_and_deeply_nested_manifests_fail_cleanly(dataset, tmp_path, capsys):
    manifest_path, _, _ = dataset
    missing = _cli(dataset, tmp_path)
    missing[1] = str(tmp_path / "absent.json")
    with pytest.raises(SystemExit, match="not a readable file"):
        bench.main(missing)
    manifest_path.write_text("[" * 100000 + "]" * 100000)
    with pytest.raises(SystemExit, match="not valid JSON"):
        bench.main(_cli(dataset, tmp_path))


def test_output_inside_repository_is_restricted(dataset, tmp_path):
    argv = _cli(dataset, tmp_path)
    argv[-1] = str(_SCRIPT.parent / "report.json")
    with pytest.raises(SystemExit, match="docs/benchmarks"):
        bench.main(argv)
    assert not (_SCRIPT.parent / "report.json").exists()


def test_symlinks_into_the_repository_are_not_followed(dataset, tmp_path):
    manifest_path, images, responses = dataset
    (images / "exact.jpg").unlink()
    (images / "exact.jpg").symlink_to(_SCRIPT)
    (responses / "two-runners.json").unlink()
    (responses / "two-runners.json").symlink_to(_SCRIPT)
    manifest = bench.load_manifest(json.loads(manifest_path.read_text()))
    result = bench.run(manifest, images, bench.RecordedResponses(responses))
    assert result.errors["image_unreadable"] == 1
    assert result.errors["recognition_unavailable"] == 1


def test_case_variant_of_the_repository_path_is_refused(dataset, tmp_path):
    variant = Path(str(_SCRIPT.parent).swapcase())
    if not variant.exists():
        pytest.skip("case-sensitive filesystem")
    argv = _cli(dataset, tmp_path)
    argv[3] = str(variant)
    with pytest.raises(SystemExit, match="outside the repository"):
        bench.main(argv)


def test_fifo_response_is_refused_without_blocking(dataset, tmp_path):
    import os

    manifest_path, images, responses = dataset
    (responses / "exact.json").unlink()
    os.mkfifo(responses / "exact.json")
    manifest = bench.load_manifest(json.loads(manifest_path.read_text()))
    result = bench.run(manifest, images, bench.RecordedResponses(responses))
    assert result.errors["recognition_unavailable"] == 1
