# Saved experiment results

Committed JSON outputs that the reports and the dashboard quote. Each was produced by a script in
`scripts/r5/`; re-running the script reproduces it (organiser data in `data/`).

| Folder | Contents |
|---|---|
| `phase0/` | Data audit and the reproduced organiser baseline |
| `phase2/` | Classifier folds, including the locked fold (weeks 12 to 13, scored once) |
| `phase3/` | Detector bench, the public incident (EX-1) diagnostic, the public `evaluate.py` score |
| `phase4/` | Incident-association checks |
| `audit/`, `master_audit/` | Final audits: baseline on the same folds, P1 queue, out-of-time evidence, minimum score |
| `judge_demo/` | Figures used by the judge demo |
