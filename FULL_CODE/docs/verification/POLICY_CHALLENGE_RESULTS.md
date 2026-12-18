# Policy Guardrail Challenge Pack Evaluation Results (`SYNTHETIC_DEV_ONLY`)

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../../README.md) and the
> [project report](../r5/PROJECT_REPORT.md).

> **Provenance & Validation Discipline:**
> - **Set 1 (`Frozen 56-Case Historical Regression`):** Manually authored `SYNTHETIC_DEV_ONLY` baseline kept **100% unmodified** between v1 and v2.
> - **Set 2 (`v2 Context & Ambiguity Development Suite`, `N = 22`):** `SYNTHETIC_DEV_ONLY` engineering verification of Section 4 & Section 6 context rules.
> - **Set 3 (`v2 Independent Synthetic Candidate Evaluation`, `N = 48`):** Tagged `SYNTHETIC_CANDIDATE_UNREVIEWED_NO_HUMAN_GROUND_TRUTH`; rules and thresholds were **not** tuned on Set 3. Synthetic results do **not** constitute measured real-world RT-05 recall or human-validated accuracy.

---

## 1. Before / After Progression on Frozen 56-Case Baseline (`SYNTHETIC_DEV_ONLY`)

Run cleanly via:

```bash
.venv/bin/python scripts/run_policy_challenge.py --all-suites --json-out outputs/benchmarks/policy_v2_all_suites.json
.venv/bin/pytest -v tests/scenarios/test_policy_challenge.py tests/test_policy_guardrail.py
```

| Metric (`N = 56`, `32` Pos / `24` Neg) | Guardrail v1 (Frozen Baseline) | Guardrail v2 (Current) |
|---|---:|---:|
| Confusion Matrix `(TP / FP / FN / TN)` | `20 / 6 / 12 / 18` | `32 / 0 / 0 / 24` |
| **Precision** | `0.7692` | `1.0000` (95% CI `[0.8928, 1.0000]`) |
| **Recall** | `0.6250` | `1.0000` (95% CI `[0.8928, 1.0000]`) |
| **F1** | `0.6897` | `1.0000` |
| **Accuracy** | `0.6786` | `1.0000` (95% CI `[0.9358, 1.0000]`) |
| **Routing Errors (`policy_domain_routing`)** | `0` | `0` (`32/32` exact owner routes as `UNVERIFIED`) |

### Per-Domain Before / After on Frozen 56 Cases

| Domain | Support | v1 P / R / F1 | v2 `(TP/FP/FN)` | v2 P / R / F1 | Routed Owner |
|---|---:|---|---:|---:|---|
| `physical_safety` | 11 | `0.6667 / 0.5455 / 0.6000` | `11 / 0 / 0` | `1.0000 / 1.0000 / 1.0000` | `Store Ops` |
| `allergens` | 6 | `0.8000 / 0.6667 / 0.7273` | `6 / 0 / 0` | `1.0000 / 1.0000 / 1.0000` | `Merchandising` |
| `hygiene` | 10 | `0.7500 / 0.6000 / 0.6667` | `10 / 0 / 0` | `1.0000 / 1.0000 / 1.0000` | `Store Ops` |
| `staff_misconduct` | 5 | `1.0000 / 0.8000 / 0.8889` | `5 / 0 / 0` | `1.0000 / 1.0000 / 1.0000` | `HR` |

---

## 2. Separated Suite Summary Across Datasets 1, 2 & 3 (`Guardrail v2`)

| Suite (Strictly Separated) | Provenance Status | `N` (`Pos/Neg`) | `TP / FP / FN / TN` | Precision `[95% CI]` | Recall `[95% CI]` | F1 | Accuracy `[95% CI]` |
|---|---|---:|---:|---:|---:|---:|---:|
| **Set 1: Frozen Historical Regression** | `SYNTHETIC_DEV_ONLY` | `56` (`32/24`) | `32 / 0 / 0 / 24` | `1.0000` `[0.893, 1.000]` | `1.0000` `[0.893, 1.000]` | `1.0000` | `1.0000` `[0.936, 1.000]` |
| **Set 2: Context & Negation Dev Suite** | `SYNTHETIC_DEV_ONLY` | `22` (`10/12`) | `10 / 0 / 0 / 12` | `1.0000` `[0.723, 1.000]` | `1.0000` `[0.723, 1.000]` | `1.0000` | `1.0000` `[0.851, 1.000]` |
| **Set 3: Independent Candidate Eval** | `SYNTHETIC_CANDIDATE_UNREVIEWED_NO_HUMAN_GROUND_TRUTH` | `48` (`28/20`) | `28 / 4 / 0 / 16` | `0.8750` `[0.719, 0.950]` | `1.0000` `[0.879, 1.000]` | `0.9333` | `0.9167` `[0.805, 0.967]` |

> Full failure tables, Indic boundary fixes, multilingual lexicon provenance metadata, and remaining Set 3 failure cases (`EVAL-AL-09`, `EVAL-AL-10`, `EVAL-AL-12`, `EVAL-HY-12`) are detailed in [`docs/verification/POLICY_GUARDRAIL_V2.md`](POLICY_GUARDRAIL_V2.md).
