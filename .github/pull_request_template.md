## Summary

Briefly describe what this pull request changes and which component(s) it touches.

## Verification Checklist

- [ ] Verified `.venv/bin/pytest -v -ra` passes (or documented explicitly skipped `[muril]` tests when `torch` is absent)
- [ ] Ran `git diff --check` with zero whitespace errors
- [ ] Confirmed no raw customer data, secrets, model weights (`.joblib`/`.bin`/`.safetensors`), or machine-specific home-directory paths are included
- [ ] Preserved frozen Level 1 statistical & policy design invariants (or attached dedicated justification + regression tests)
- [ ] Updated relevant docs under `docs/` or `README.md` cleanly
