# P3-019 bib OCR benchmark method

Harness: `scripts/bib_benchmark.py`. Tests: `apps/api/tests/test_bib_benchmark.py`
(`uv run --project apps/api pytest -q apps/api/tests -k benchmark`). The results are a
**benchmark candidate** for the D-03 sign-off, not an accuracy guarantee.

## What is measured

The harness runs the existing pipeline unchanged: `recognition_image` (validation, EXIF
orientation, metadata-free JPEG within 5 MB), then Rekognition **DetectText** through
`RekognitionRecognition` / `parse_detections`, then the event's `BibRules` and the active
roster. It adds no model, face recognition, database, queue or storage access.

`select_bibs` mirrors the candidate logic in `worker/bib_ocr.py`:

- The raw `DetectedText` of every WORD and LINE detection is tested against the event
  rules literally, with no stripping, case folding or integer conversion. `"0001"` and
  `"1"` are different bibs, and `" 0001"` is rejected.
- Repeated detections of the same bib collapse to one candidate. The worker keeps the
  highest-confidence detection for each bib.
- Only bibs on the active roster become candidates.
- No confidence threshold is applied, because the worker applies none. Candidates are
  never auto-approved, so the metric measures what organizers will review.

If the selection rules in `bib_ocr.py` change, update `select_bibs` and its test as well.
The duplication exists because the task's allowed paths exclude the worker. Moving the
logic into a shared pure function there is a possible follow-up.

## Evaluation unit and counting

- **Unit:** an (image, bib) pair. For each image, *truth* is the set of labeled bibs and
  *predicted* is the set of roster candidates.
- **TP** = |predicted ∩ truth|, **FP** = |predicted − truth|, **FN** = |truth − predicted|,
  summed over all scored images (micro-averaged).
- **Precision** = TP / (TP + FP). **Recall** = TP / (TP + FN). F1 is also reported. A ratio
  with a zero denominator is reported as `null`.
- **Multiple detections:** duplicates count once. Several different bibs on one image are
  scored independently.
- **Wrong bib:** reading a different roster bib counts as one FP plus one FN.
- **Unlabeled images** (no visible bib) are kept. Any candidate on such an image is an FP,
  and those images are counted separately.
- `exact_image_rate` is the share of scored images where predicted equals truth exactly.
- `rule_accepted_before_roster` reports the same counts before the roster filter, which
  shows how much the roster check removes.
- **Excluded images:** an unreadable file, a JPEG that fails `recognition_image`, or a
  DetectText failure is counted under `excluded_errors` and left out of the ratios. Report
  the excluded count next to precision and recall. Because the worker would miss those
  bibs until a retry succeeds, the report also gives `recall_counting_excluded_as_missed`,
  which adds the excluded images' labeled bibs (`excluded_labeled_bibs`) as misses.
- Precision, recall and F1 are rounded to four places for the report; F1 is computed from
  the unrounded values.

## Manifest (kept outside the repository)

```json
{
  "version": 1,
  "bib_rules": {"allowed_characters": "0123456789", "min_length": 1, "max_length": 6, "prefix": null},
  "roster": ["0001", "0002"],
  "images": [{"id": "img-0001", "path": "batch1/0001.jpg", "bibs": ["0001"]}]
}
```

- Bibs are strings, so leading zeros are preserved.
- `version` must be the integer 1, and `bib_rules` must have exactly its four fields.
- Every labeled bib must be on the roster and accepted by the rules.
- Paths are relative to `--dataset-root` and must not contain `..`.
- Image ids and paths must be unique ignoring letter case, because ids name response
  files and macOS filesystems are case-insensitive.
- The manifest is limited to 5,000 images.
- Labels should list every legible bib of a registered runner. Sponsor text and partly
  hidden bibs are not labeled.

## Cost

Cost per image = DetectText calls × price per 1,000 images ÷ 1,000 ÷ images in the
manifest (all images, including any excluded before a call). The worker makes one call per photo, and rematches reuse stored evidence.

- Calls that fail are counted as billed, which is a conservative assumption.
- The price is passed with `--price-per-1000-usd` (0 to 1,000 USD). Confirm the current
  regional AWS price on the run date.
- Offline runs report `calls_billed_in_this_run: 0`.

## Privacy and approvals

- The CLI refuses a manifest, image root or responses directory inside the repository. It
  compares file identity, so differently-cased paths and symlinks cannot bypass the check,
  and it refuses images or response files that are symlinks into the repository, FIFOs,
  devices or oversized (manifest 20 MB, response 1 MB, image 50 MB).
  Image and response files that are themselves symlinks are not followed; copy the
  files into the private dataset folder instead.
- `--output` must be outside the repository or a `docs/benchmarks/*.json` file.
- The report holds counts, ratios and the manifest SHA-256 only. It contains no bibs, image
  ids, paths, OCR text or URLs, and manifest errors do not echo labels.
- `--live` needs `--approval-record` and `--region`. The whole manifest is validated
  before any AWS client is created.
- `--approval-record` is an unchecked reference (a short path or ticket id, letters,
  digits and `._:/#-` only). It is copied into the report but proves nothing: it is not
  an approval and must not contain personal data.
- The run uses whatever AWS credentials and account are active in the environment. The
  operator must confirm they are the approved development account before `--live`.
- Do not run `--live` until the owner has recorded **real_participant_data**,
  **production_aws** and **retention_deletion** for the consenting 1,000–2,000 image
  dataset (#22). The images must stay in the approved private location and be deleted
  after the run, with the deletion recorded.
- The offline `--responses` mode re-scores saved DetectText responses. Those files contain
  OCR text and must also stay in the private location.

## Report template for the live run

Record the following with the aggregate JSON:

- sample size and number of excluded images
- how the labels were made
- rule configuration
- confusion counts
- price source and date
- recognition error patterns described in words, with no examples copied from the data
- the deletion record
