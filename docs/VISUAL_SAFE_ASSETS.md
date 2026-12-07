# Visual assets: safe/free sources (audit 2026-12-03)

Local V3 visual pipeline keeps only license-clean models. The following public
sources are candidates for validation or re-training. They are **not vendored**
into `V3_APP`; download only into a separate local eval cache.

## Stamp / seal

| Source | License | Size / contents | Use |
|---|---|---|---|
| [mapo80/stamps — Clean Core Stamp Detection](https://huggingface.co/datasets/mapo80/stamps) | **CC BY 4.0** | 7,854 images / 12,659 boxes; 6,608 positive, 1,246 negative; train/val/test YOLO zips | validation + fine-tune |
| [Roboflow Universe — seals and signatures](https://universe.roboflow.com/df-ngwfp/seals-and-signatures) | **CC BY 4.0** | seal/signature detection | supplemental validation |
| [Ooredoo-Group/ooredoo-stamp-detection](https://huggingface.co/Ooredoo-Group/ooredoo-stamp-detection) | model **Apache-2.0** | fine-tuned YOLOS, 350 images / 711 boxes, data sources Kaggle+HF (unspecified) | current optional stamp model; provenance still upstream-limited |

## Signature / handwriting

| Source | License | Size / contents | Use |
|---|---|---|---|
| [papaz714/signverod](https://huggingface.co/datasets/papaz714/signverod) | **Apache-2.0** | 2,576 scanned docs / 7,103 boxes; signature, initials, redaction, date | validation + threshold tuning |
| [Goutham15/SigDetectVerifyFlow](https://huggingface.co/datasets/Goutham15/SigDetectVerifyFlow) | **Apache-2.0** | signature detection + verification | supplemental validation |

## Negative / document background

`mapo80/stamps` already includes 1,246 negative images rebuilt from `RVL-CDIP`
and `FUNSD`, split across train/val/test. These are preferable for false-positive
tuning over scraped web images.

## Faces

MediaPipe Face models are **Apache-2.0** and already used by V3. Do not add
WIDER FACE / NC-ND weights.

## Notes

- Full mapo80 storage is ~7.3 GB; download the test split or a subset for local
  evaluation. SignverOD is ~513 MB (2 parquet shards).
- Every downloaded image still needs attribution/metadata review before it can
  be redistributed; CC BY 4.0 requires attribution.
- These datasets improve **visual precision**, not human-gold acceptance.
- Current local gate result for Ooredoo remains `WARN: upstream-limited` until
  its 350-image training sources are documented or the model is replaced by a
  model trained on mapo80 CC BY 4.0.
