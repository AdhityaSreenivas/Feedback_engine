# Contributing to Feedback Engine

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../README.md) and the
> [project report](docs/r5/PROJECT_REPORT.md).

Thank you for contributing to **Feedback Engine — Voice-of-Store Intelligence Platform**. Please follow these engineering, data-governance, and quality practices so contributions integrate cleanly.

---

## 1. Development Setup

Requirements: Python `>= 3.11` and `git`. Core development and testing do **not** require PyTorch or HuggingFace weights.

```bash
git clone https://github.com/AdhityaSreenivas/Feedback_engine.git
cd Feedback_engine
make setup        # creates .venv cleanly and installs .[dev,dashboard] without torch
```

See [README.md](README.md#installation-and-quick-start) or `make setup-core` / `make setup-muril` for specialized environments.

---

## 2. Running Tests & Quality Gates

Before opening a pull request, ensure all repository gates pass cleanly:

```bash
# Run full test suite (torch-only unit tests skip cleanly when [muril] is absent)
.venv/bin/pytest -v -ra

# Run with branch coverage
.venv/bin/pytest --cov=src/feedback_engine --cov-branch --cov-report=term-missing -ra

# Verify synthetic demo workflow & Round 2 readiness checks
make demo
make validate-data
make clean-demo

# Hygiene & patch check
git diff --check
```

---

## 3. Architectural & Engineering Guardrails

1. **Preserve the Frozen Level 1 Statistical & Policy Design:**
   - Do **not** alter [`src/feedback_engine/anomaly/`](src/feedback_engine/anomaly/), [`src/feedback_engine/policy/`](src/feedback_engine/policy/), [`src/feedback_engine/dedup/`](src/feedback_engine/dedup/), or Level 1 escalation thresholds unless fixing an unambiguously verified bug with matching regression tests.
   - Keep `google/muril-base-cased` strictly opt-in (`level2_muril.enabled: false`), lazily imported, and locked to `trust_remote_code=False`. Never silently replace the TF-IDF baseline without adjudicated RT-05 evaluation evidence.
2. **Never Mutate `raw_text` or Mask Unverified Incidents:**
   - Source feedback strings live unmodified in `RawRecord.raw_text`. Perform cleaning only on derived fields (`NormalizedRecord.norm_text`).
   - Safety guardrail triggers remain `VerificationStatus.UNVERIFIED` until confirmed by human review, and `DUPLICATE_CANDIDATE` rows must not be misrepresented as verified multi-user consensus.
3. **Code Quality:**
   - Keep schema boundaries typed with Pydantic models in [`src/feedback_engine/contracts/schemas.py`](src/feedback_engine/contracts/schemas.py).
   - Never hardcode machine-specific home-directory paths in code, tests, scripts, or docs.
   - Never transmit feedback text or credentials over external APIs or commit secrets.

---

## 4. Strict Data, Provenance & Licensing Rules

- **Never commit raw customer feedback, real store datasets, or `.joblib` / model weight checkpoints** into Git.
- **Tag synthetic data explicitly:** Test fixtures and demo datasets must carry `provenance_tag="SYNTHETIC_DEV_ONLY"` or `"SYNTHETIC_DEMO_ONLY"`. Never mix synthetic records into non-synthetic evaluations or report synthetic outcomes as real RT-05 accuracy.
- **Respect third-party licenses:** Check [`data/raw/DATASET_MANIFEST.yaml`](data/raw/DATASET_MANIFEST.yaml) before referencing external corpora (`CC BY-NC-SA 4.0` non-commercial restrictions apply to several public datasets; `STAR-IL-Corpus` remains `QUARANTINED`).
- **Reject sentiment substitution:** Never convert public sentiment polarity (`positive`/`negative`/`neutral`) or generic chatbot intents into RT-05 operational labels.

---

## 5. Pull Request Expectations

1. Keep PRs focused and well-scoped; use `.github/pull_request_template.md`.
2. Add or update unit/integration tests under [`tests/`](tests/) covering any bug fix or behavioral change.
3. Update relevant documentation under [`docs/`](docs/) when interfaces, configs, or workflows change, and verify every internal link cleanly.
