# Settings (change on site without code edits)

| File | Controls |
|---|---|
| `detector.json` | Weekly detector: minimum score, flags a week, evidence rules, ramp and chain-wide context |
| `product.json` | Briefs and dashboard: escalation rule, the optional wider P1 rule, brief sizes |
| `personas.json` | Sign-in: session length, idle timeout, lock-out, HR-sensitive issue types, store designations |
| `lab.json`, `lab_templates.json` | Custom dataset lab: upload limits, time split, column-mapping templates |

Each file is read by `src/feedback_engine/r5/settings.py` over safe defaults. The on-site drills in
`tests/r5/test_onsite_drills.py` change these files and check the effect; see `docs/r5/ONSITE_PLAYBOOK.md`.
