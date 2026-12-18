# Data Flow & Provenance Lifecycle

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../../README.md) and the
> [project report](../r5/PROJECT_REPORT.md).

This document traces a feedback item from initial file ingress to regional PDF brief generation and dashboard drill-down, highlighting where data is validated, normalized, deduplicated, aggregated, masked, or isolated.

---

## 1. End-to-End Data Flow Diagram

```mermaid
sequenceDiagram
    participant Src as Source Files (CSV/Parquet/NDJSON)
    participant Ing as Ingestion (loader.py / security.py)
    participant Nrm as Normalisation (cleaner.py)
    participant Ded as Exact Dedup (exact.py)
    participant Pol as Safety Gate (guardrail.py)
    participant Cls as ML Baseline (classifier.py)
    participant St as Stats & Multiple Testing (anomaly/)
    participant Rte as Routing (escalation.py)
    participant Out as Dashboard & ReportLab PDF

    Src->>Ing: Read up to 50 MiB / 100k rows
    Ing->>Ing: Validate RawRecord + StoreMasterRecord + Naive UTC
    Note over Ing: raw_text frozen byte-for-byte in memory & Parquet/DuckDB
    Ing->>Nrm: RawRecord[]
    Nrm-->>Ded: NormalizedRecord[] (norm_text + cues)
    Nrm-->>Pol: NormalizedRecord[] (policy evaluation on vol=1)
    Nrm-->>Cls: NormalizedRecord[] + RawRecord[] features
    Ded-->>St: eligible_for_counting (drops CONFIRMED_DUPLICATE & CROSS_CHANNEL_COPY)
    Cls-->>St: pred_issue + actionability_prob >= tau (and warmup audit)
    St-->>Rte: AnomalySignal[] over fixed |S| x |I| family (q_BY)
    Pol-->>Rte: PolicyAlert[] (independent Vol=1 HIGH_SAFETY_REVIEW)
    Ded-->>Rte: Preserves canonical/supporting IDs + duplicate_candidate_flag
    Cls-->>Rte: Preserves classifier pred_severity & confidences
    Rte-->>Out: EscalationItem[] across 5 owning teams
    Note over Out: CSV export neutralizes formulas; PDF brief masks display PII
```

---

## 2. Stage-by-Stage Transformations & Retention Rules

### Stage 0 — Ingress & Byte-Exact Preservation (`loader.py`, `security.py`)
- **Accepted inputs:** `.csv` (`try_parse_dates=False`), `.parquet` (lazy `scan_parquet().select(pl.len())` row guard), and `.jsonl` / `.ndjson`.
- **Uploads:** Browser bytes in Streamlit are written strictly inside `tempfile.TemporaryDirectory()` with UUID-prefixed filenames, parsed into memory, and deleted immediately in `finally:`.
- **Canonical identifiers:** If `record_id` is absent, `_make_immutable_record_id()` derives `"REC-" + sha256(row_index | source_record_id | source_channel | store_id | timestamp | raw_text)[:16]`.
- **Timezone alignment:** Tz-aware timestamps (e.g., `...Z`, `+05:30`) are converted to naive UTC (`astimezone(timezone.utc).replace(tzinfo=None)`) identically in both `readiness.py` and `loader.py:validate_raw_records()`.
- **Storage (`persist_raw_artifacts`):** Batch CLI persists `raw_records.parquet` and `store_master.parquet` with explicit Polars schemas (`pl.String`, `pl.Datetime`, `pl.Float64` so nullable metadata past row 100 never fails inference) and registers tables in DuckDB. `RawRecord.raw_text` is never modified.

### Stage 1 — Normalisation (`cleaner.py`)
- Outputs `NormalizedRecord` preserving `raw_text` identically while constructing `norm_text`:
  - NFKC Unicode normalization (`unicodedata.normalize("NFKC", ...)`)
  - Channel-specific cleaning (call-centre `"thank you for calling..."`, `"agent:"`, `"caller:"` boilerplate removal; WhatsApp shorthand such as `frzr -> freezer`, `chlr -> chiller`, `oot -> out of stock`)
  - Emoji tokenization (`😡 -> [EMOJI_ANGRY]`, `🐛 -> [EMOJI_PEST]`, `⚠️ -> [EMOJI_WARN]`, etc.)
  - Elongation collapsing (`_collapse_elongations`) + bounded RapidFuzz (`fuzz.ratio >= 88`) repair against `CANONICAL_RETAIL_VOCAB`
  - Extracts `is_truncated` (trailing `...`/`..`/`…`), `has_numeric_unit`, `asset_entities`, and language script/code-mix tags (`DEVANAGARI_SCRIPT`, `TAMIL_SCRIPT`, `HINGLISH`, `TAMIL_ROMAN`, `MARATHI_ROMAN`, `EN`).

### Stage 2 — Identity-Aware Deduplication (`exact.py`)
All raw records are **retained** and receive an explicit `DeduplicationResult`:
- **`CONFIRMED_DUPLICATE`** (`eligible_for_counting = False`): Exact duplicate `(store_id, channel, message_id)`, same `(store_id, ingestion_provenance, source_record_id)`, or identical normalized text by the same `reporter_id` within `72` hours.
- **`CROSS_CHANNEL_COPY`** (`eligible_for_counting = False`): Explicit `copy_provenance_id` reference (with deferred two-pass linking for out-of-order ingestion) or identical `source_record_id` across channels under different `record_id`s.
- **`INDEPENDENT_IDENTICAL`** (`eligible_for_counting = True`): Identical normalized text within `72h` with **verified distinct** `reporter_id` / `message_id` / `source_record_id`—explicitly preserved as independent customer corroboration.
- **`DUPLICATE_CANDIDATE`** (`eligible_for_counting = True`, `duplicate_candidate_flag = True`): Same `(store_id, channel, normalized_hash)` within `72h` lacking verifying identity IDs; retained conservatively in counts while flagged visibly in dashboard corroboration breakdowns (`view_models.py`) so analysts do not conflate ambiguous repeats with confirmed multi-person consensus.

### Stage 3 — Parallel Safety Guardrail & Three-Head Classification
- **Safety Gate (`guardrail.py`):** Evaluates every `NormalizedRecord` independently of ML volume or predictions across `physical_safety`, `allergens`, `hygiene`, and `staff_misconduct`. Negated clauses suppress flags unless a second active hazard clause or quoted-denial cue overrides (`is_quoted_or_denial`). Never overwrites classifier `PredictionOutput.pred_severity`.
- **ML Inference (`classifier.py`, `infer.py`):** Runs shared `Level1FeaturePipeline` (Char `3–5`, Word `1–2`, channel one-hot, `7` normalized metadata scalars) into `issue_head`, `severity_head`, and `action_head`, returning `PredictionOutput`. Unlabelled held-out stores run warm-up flagging via `is_heldout_store_warmup`.

### Stage 4 — Baseline, Statistical Surveillance & Dispositions (`anomaly/`, `runner.py`, `escalation.py`)
- Only dedup-eligible events meeting `actionability_prob >= tau` (`0.65`) and `issue_confidence >= 0.35` (`prepare_heldout_warmup_counts`) increment statistical daily store-issue tables.
- Pre-horizon history (`history < horizon_start - guard_band_days`) estimates weekday factors `gamma_d`, complete-grid Empirical Bayes priors, and per-pair Gamma posteriors.
- Current `fixed_horizon_days` (`14`) evaluates rolling Negative Binomial bursts (`[2, 3]` days), Poisson LLR CUSUM, Besag–Clifford adaptive Monte Carlo calibration, Bonferroni combination, and BY FDR across `M = |S| x |I|`.
- Stage 6 builds one `EscalationItem` per policy-triggered record (`HIGH_SAFETY_REVIEW`, `final_severity = HIGH`, `UNVERIFIED`, `vol = 1`) and groups remaining eligible records by `(store_id, pred_issue)` into `OPERATIONAL_ESCALATION`, `WATCHLIST`, or `SUPPRESSED`.

### Stage 5 — Presentation, Masking & Export Controls
- **Interactive UI (`views.py`, `app.py`):** Uploaded/local workspaces stay in `st.session_state` (`FilteredView` filters without mutating source objects). Verbatim `raw_text` remains accessible in **Evidence Drill-Down** and **Safety Centre** for authorized investigation; team queue table quotes apply `mask_pii_for_display()`.
- **CSV Exports (`views.py`, `annotation/workflow.py`):** `sanitize_rows_for_csv()` prefixes leading `'=` / `'+` / `'-` / `'@` / tab / CR strings cleanly so desktop Excel/Sheets cannot evaluate injected formulas, without altering raw pipeline records.
- **PDF Briefs (`regional_brief.py`):** Renders XML-escaped, PII-masked 1-page briefs including explicit synthetic fixture banners whenever `SYNTHETIC_*` provenance tags are present (`21b4550`).
