# Feedback Engine — Security, Privacy & Data Integrity Posture

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../README.md) and the
> [project report](r5/PROJECT_REPORT.md).

This document describes the defensive security architecture, trust boundaries, data handling rules, safeguards, and known residual risks of the **Voice-of-Store Engine** (`Feedback_engine`).

> **Scope Statement:** This document describes technical safeguards verified by code inspection and automated regression tests on this repository. It does **not** claim formal security certification, SOC 2 / ISO 27001 accreditation, or GDPR/DPDP legal compliance.

---

## 1. Threat Model & Deployment Scope
- **Target Execution Model:** Single-operator / regional analyst local control room (or internal VPC workstation) running Python `3.11+` and Streamlit on localhost, alongside batch CLI scripts (`scripts/run_level1.py`, `scripts/validate_round2_data.py`, `scripts/evaluate_model_candidates.py`).
- **Primary Untrusted Inputs:** Customer/staff feedback rows (`raw_text`, `region`, `store_id`, filenames) uploaded via browser (`CSV`, `Parquet`, `NDJSON`) or loaded from local data files, and exported CSVs/PDFs opened in desktop spreadsheet or PDF viewers.
- **Trusted Assets:** Application code (`src/`), YAML configs (`configs/`), and verified Level 1 `.joblib` bundles generated under operator control inside approved model asset directories.
- **Zero External Telemetry or Cloud LLM Transmission:** Feedback text is never transmitted to external LLM APIs, third-party analytics endpoints, or shared multi-user caches. `.streamlit/config.toml` sets `gatherUsageStats = false` and `showErrorDetails = "none"`.

---

## 2. End-to-End Data Flow & Trust Boundaries

1. **Ingress (`app.py` → `data_loader.py` / `ingestion/loader.py`):**
   - Browser uploads are validated for allowed extensions (`.csv`, `.parquet`, `.jsonl`, `.ndjson`), sanitized to UUID-prefixed names inside `tempfile.TemporaryDirectory()`, checked against byte and row limits before parsing, parsed via `Polars` (`try_parse_dates=False` for CSV), immediately unlinked in `finally:`, and cleaned on context exit.
   - Remote URIs (`http://`, `https://`, `s3://`, `file://`, `ftp://`) and UNC network shares are blocked (`reject_remote_uri()`).
2. **Validation & Frozen Core (`contracts/` → `normalisation/` → `policy/` → `models/` → `dedup/` → `anomaly/` → `routing/`):**
   - Pydantic schemas validate field types and preserve `raw_text` byte-for-byte in memory (`RawRecord`).
   - Session workspaces from Uploaded/Local Data Mode reside solely inside Streamlit `st.session_state` (never placed in `@st.cache_data`).
3. **Egress (`reporting/regional_brief.py`, `dashboard/views.py`, `annotation/workflow.py`):**
   - CSV downloads neutralize spreadsheet formula triggers (`'=` prefixing) without modifying underlying `RawRecord.raw_text`.
   - ReportLab PDF generation XML-escapes dynamic fields (`_pdf_safe`), redacts obvious PII patterns in brief/preview quotes (`mask_pii_for_display`), and constrains filenames via `safe_filename_token()` + `safe_child_path()`.

---

## 3. Upload Limits & Parser Protections
Implemented in [`src/feedback_engine/security.py`](../src/feedback_engine/security.py), [`loader.py`](../src/feedback_engine/ingestion/loader.py), and [`readiness.py`](../src/feedback_engine/ingestion/readiness.py):
- **Maximum Byte Size:** `50 MiB` (`52,428,800` bytes) default, configurable via `FEEDBACK_ENGINE_MAX_UPLOAD_BYTES`.
- **Maximum Row Count:** `100,000` rows default, configurable via `FEEDBACK_ENGINE_MAX_ROWS` (Parquet checked lazily via `pl.scan_parquet(...).select(pl.len())`; CSV/NDJSON bounded with `n_rows=max_rows+1`).
- **Explicit Fail-Closed Behaviour:** Exceeding limits or supplying malformed UTF-8 / corrupt binary files raises an explicit, sanitized `ValueError`—rows are **never silently truncated** or dropped.

---

## 4. Model, Hugging Face & Configuration Trust Rules
- **Untrusted Model Uploads Blocked:** `.joblib`, `.pkl`, `.pickle`, `.pt`, `.bin`, `.safetensors`, and archive extensions (`.zip`, `.tar`, `.gz`) are rejected by upload validators (`DISALLOWED_MODEL_OR_ARCHIVE_EXTENSIONS`) and `load_local_or_uploaded_workspace(..., model_artifact_bytes=...)`.
- **Trusted Model Discovery in UI:** Interactive UI (`app.py`) replaces arbitrary filesystem `text_input` paths with `discover_trusted_model_artifacts()`, allowing selection only of `.joblib` artifacts inside `<repo>/data/processed`, `<repo>/outputs`, or server-configured `FEEDBACK_ENGINE_TRUSTED_MODEL_DIR`. `Level1ClassifierBundle.load()` rejects non-`.joblib` suffixes and verifies `isinstance(..., Level1ClassifierBundle)`.
- **YAML Config Hardening:** All YAML files load via `yaml.safe_load` (`config.py`), and UI sessions enforce `resolve_trusted_config_dir(..., enforce_trusted_root=True)`.
- **Hugging Face MuRIL (`google/muril-base-cased`):** Strictly opt-in (`level2_muril.enabled: false`), lazily imported, and hardcoded to `trust_remote_code=False`.

---

## 5. Sensitive Data & Privacy Handling
- **Evidence Preservation vs. Display/Log Minimisation:**
  - `RawRecord.raw_text` retains exact original customer/staff text locally for authorised safety and incident investigation (`Issue Investigation & Evidence Drill-Down`, `Safety & Policy Review Centre`).
  - `SanitizingLogFilter` (`_PIIRedactingFilter` in [`logging_utils.py`](../src/feedback_engine/logging_utils.py)) masks email addresses (`[EMAIL_REDACTED]`), 10–15 digit phone numbers (`[PHONE_REDACTED]`), and 12–19 digit card/ID numbers (`[ID_REDACTED]`) in emitted logs while preserving ISO dates (`2026-11-10`), store IDs (`S-01`), and numeric metrics (`+9C`).
  - Summary previews (`Team Work Queues` `sample_quote`, `Regional PDF Export` table quotes, and `regional_brief.py` PDF brief quotes) apply `mask_pii_for_display()`.
  - Annotation exports (`export_records_for_annotation()`) exclude `reporter_id`, `message_id`, and metadata columns.
  - UI exception messages pass through `sanitize_error_message()` to strip local home/temp directory paths (`/Users/...`, `/private/var/...`).
- **Temporary-File Retention:** Uploaded bytes and PDF intermediates are created exclusively inside Python `tempfile.TemporaryDirectory()` contexts with sanitized filenames, deleted immediately on completion or exception, and never persisted to repository folders.

---

## 6. Export Safeguards
- **CSV Formula Injection Neutralisation:** `_df_csv_bytes()` (`views.py`), `export_records_for_annotation()`, and `prepare_evaluation_ready_annotations()` (`annotation/workflow.py`) sanitize every string cell starting (raw or after leading spaces) with `=`, `+`, `-`, `@`, `\t`, or `\r` by prefixing `'`, while keeping numeric `int`/`float` cells intact and leaving in-memory evidence untouched.
- **PDF Markup & Traversal Safeguards:** `_pdf_safe()` applies XML entity escaping and control-character stripping before ReportLab `Paragraph()` parsing; `safe_filename_token()` + `safe_child_path()` prevent directory traversal via malicious `region` or `team` identifiers.

---

## 7. Known Residual Risks & Limitations
1. **No Built-In Multi-User Authentication or RBAC:** Streamlit runs as a single-trust browser interface. If exposed beyond `localhost`, deploy behind an authenticating reverse proxy (SSO/OAuth + TLS) with network isolation.
2. **`joblib` Deserialization In Trusted Roots:** Artifacts inside `data/processed/` or `FEEDBACK_ENGINE_TRUSTED_MODEL_DIR` use Python `joblib`/`pickle`; operators must protect write permissions on those directories so untrusted artifacts cannot be dropped there.
3. **Host Local Path Access Mode:** In `"Local Filesystem Paths"` mode (intended for local single-user execution), operators provide host file paths to CSV/Parquet/NDJSON tables; multi-tenant deployments should disable host-path input via deployment wrapper or OS permissions.
4. **PII Regex Masking Scope:** Pattern-based redaction catches common email, phone, and long numeric sequences, not unstructured personal names or physical addresses inside verbatim incident review text.
5. **PyPI Dependency Vulnerability Audit Scope:** `pip-audit --path .venv/lib/python3.11/site-packages --desc` checked installed external distributions against the PyPI advisory database during the Post-Build Validation Sprint and reported **`No known vulnerabilities found`** (local editable `feedback-engine 0.1.0` excluded as non-PyPI), alongside clean `pip check` resolution. Re-run `pip-audit` in CI whenever dependencies or lockfiles update.
