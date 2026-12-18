# RT-05 scripts

Run from the repository root with the organiser CSVs in `data/`.

| Script | Purpose |
|---|---|
| `phase0_data_audit.py`, `reproduce_baseline.sh` | Data audit; reproduce the organiser baseline |
| `phase2_classifier.py` | Train and evaluate the classifier; write `submission/R5_predictions.csv` |
| `make_flags.py` | Run the detector for every week; write `submission/R5_emerging_flags.csv` |
| `phase3_*.py`, `phase4_association_check.py` | Detector bench, evidence and EX-1 diagnostics, association checks |
| `make_briefs.py` | One-page regional PDF briefs for an as-of week |
| `audit_final.py`, `audit_master.py`, `audit_min_score.py` | Final audit measurements (results in `experiments/r5/audit/`) |
| `make_traceability.py` | Rebuild the requirement traceability table |
| `seed_demo_users.py` | Create the demo sign-in accounts (one per role, plus the judge) |
| `exp_judge_demo.py` | Figures for the judge demo |
| `verify_all.py` | One command: submission files, evidence rule, flag cap, evaluator, locked fold, detector reproduction, Sunday cut-off (PASS/FAIL per line) |
| `make_zip.sh`, `rehearse_zip.py` | Build `dist/ZE26R13_RT05.zip` from a fresh clone; rehearse it offline with the untouched evaluator |
