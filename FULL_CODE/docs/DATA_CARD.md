# Data Card — Feedback Engine

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../README.md) and the
> [project report](r5/PROJECT_REPORT.md).

This Data Card specifies expected organiser schemas, multi-channel/multilingual inputs, annotation contracts, synthetic-data boundaries, third-party dataset governance, and privacy controls for **Feedback Engine — Voice-of-Store Intelligence Platform**.

> **Current Status:** Organiser Round 2 datasets (`~40k` records, `store_master`, ~30-class taxonomy) and human-reviewed RT-05 labels (`0` labelled rows currently) have **not yet been released**. All existing shipped outputs come from synthetic generators tagged `SYNTHETIC_DEV_ONLY` or `SYNTHETIC_DEMO_ONLY`.

---

## 1. Operational Scope: Four Channels & Multilingual Text

Feedback Engine is engineered for noisy retail feedback across **4 canonical channels** (`SourceChannel` enum in [`schemas.py`](../src/feedback_engine/contracts/schemas.py)) and configured ingestion aliases ([`loader.py`](../src/feedback_engine/ingestion/loader.py)):

| Canonical Channel | Ingestion Aliases Accepted | Characteristic Text Noise |
|---|---|---|
| `online_review` | `online_reviews`, `review` | Variable length reviews, ratings, emojis, code-mixing, truncated snippets (`...`) |
| `app_rating` | `app_ratings`, `in_app` | Short complaints, payment/app crashes, star ratings, missing optional metadata |
| `staff_whatsapp` | `whatsapp`, `shift_note`, `staff_note` | Internal shorthand (`frzr`, `chlr`, `oot`, `wshrm`), asset numbers, urgent Hinglish/Marathi notes |
| `call_transcript` | `call_centre`, `call_center`, `ticket_transcript` | Agent/caller greetings, turn prefixes (`Caller:`, `Agent:`), paraphrased issues |

Supported language & script cues handled during normalisation ([`cleaner.py`](../src/feedback_engine/normalisation/cleaner.py)): English (`EN`), Hinglish (`HINGLISH`), Hindi (`DEVANAGARI_SCRIPT`), Marathi (`DEVANAGARI_SCRIPT` / `MR_ROMAN`), and Tamil (`TAMIL_SCRIPT` / `TAMIL_ROMAN`).

---

## 2. Core Data Contracts

### Feedback Table (`RawRecord`, `.csv` / `.parquet` / `.jsonl` / `.ndjson`)
- **Required fields:** `source_channel`, `store_id` (must exist in `store_master`), `timestamp` (ISO-8601; tz-aware offsets normalized consistently to naive UTC), `raw_text` (non-null string preserved byte-for-byte).
- **Optional provenance & metadata fields:** `record_id` (deterministically hashed if omitted), `source_record_id`, `rating` (`0.0–5.0`), `reporter_id`, `message_id`, `ingestion_provenance`, `copy_provenance_id`, `provenance_tag`. When IDs are missing, identical same-channel repeats conservatively become `DUPLICATE_CANDIDATE` rather than being dropped.

### Store Master Table (`StoreMasterRecord`)
- **Required fields:** `store_id` (unique), `region` (non-empty), `store_size` (`> 0.0`, exposure proxy).
- **Optional fields:** `store_format` (`default: "standard"`), `city_tier` (`default: "tier_2"`), `exposure_weight` (`> 0.0` override).

### Dual-Annotator Adjudication Schema
Defined in [`data/annotations/annotation_template.csv`](../data/annotations/annotation_template.csv) and [`data/annotations/README_ANNOTATION_HANDBOOK.md`](../data/annotations/README_ANNOTATION_HANDBOOK.md):
- Captures independent `annotator_1_*` and `annotator_2_*` labels (`issue_type`, `severity`, `actionable`, `policy_sensitive`), reviewer timestamps/IDs, `annotation_version`, adjudicator resolution (`adjudicator_*`, `adjudication_status`, `adjudication_notes`), `needs_adjudication`, and `provenance_tag`.
- Exported annotation batches strip `reporter_id`, `message_id`, and `metadata` to minimize PII exposure.

---

## 3. Tracked Third-Party & Internal Datasets (`data/raw/DATASET_MANIFEST.yaml`)

Third-party corpora are **never** committed to Git and must never be used as surrogate RT-05 operational labels:

| Dataset | Origin / License | Repo Eligibility & Restriction |
|---|---|---|
| **Organiser Round 2 RT-05 Dataset** | Real / Pending competition terms | `AWAITING_ORGANISER_RELEASE` (unreleased) |
| **Synthetic Dev & Demo Fixtures** (`SYNTHETIC_DEV_ONLY`, `SYNTHETIC_DEMO_ONLY`) | Internal deterministic generators | `software_validation_and_demo_only: true`; blocked from real evaluation |
| **L3Cube-HingCorpus / HingLID** | Public / `CC BY-NC-SA 4.0` | Non-commercial research robustness testing only; **not** for RT-05 training/eval |
| **L3Cube-MahaSent-MD** | Public / `CC BY-NC-SA 4.0` | Non-commercial Marathi robustness only; sentiment polarity rejected as RT-05 labels |
| **DravidianCodeMix** | Public / `CC-BY-4.0` | Tamil-English robustness testing only (attribution required); not RT-05 labels |
| **STAR-IL-Corpus** | Public / Unspecified license (`null`) | **`QUARANTINED`** — do not download or incorporate without LTRC IIIT-H confirmation |
| **Bitext Customer Support** | Public synthetic / `CDLA-Sharing-1.0` | Utterance stress testing only; not RT-05 operational taxonomy |
| **Customer Support on Twitter** | Public / `CC BY-NC-SA 4.0` | Non-commercial multi-turn formatting tests only (Kaggle auth); not RT-05 labels |

---

## 4. Data Quality, Provenance Separation & Privacy

- **Validation Command:** [`scripts/validate_round2_data.py`](../scripts/validate_round2_data.py) logs structured `rejected`, `recoverable`, and `warning` findings (bad timestamps, unknown stores, out-of-range ratings, unexpected categories, zero-feedback stores, concentration spikes `>35%` store / `>75%` channel) without modifying or echoing raw texts into logs.
- **Synthetic Isolation Guard:** `validate_provenance_separation()` forbids mixing `SYNTHETIC_*` records with real data and rejects synthetic inputs in evaluation commands unless explicitly opted in for software tests (`--allow-synthetic` or `--mode synthetic-software-test`).
- **Privacy Safeguards:** Logs apply `SanitizingLogFilter` (`[EMAIL_REDACTED]`, `[PHONE_REDACTED]`, `[ID_REDACTED]`); summary tables and PDFs apply `mask_pii_for_display()`; CSV downloads neutralize formula injection while keeping `RawRecord.raw_text` untouched for authorized evidence review. *(Pattern-based masking reduces accidental exposure; it does not replace human privacy governance or formal compliance review.)*
