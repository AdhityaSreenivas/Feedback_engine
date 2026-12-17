# Security Policy

## Reporting a Vulnerability

If you discover a security, privacy, or data-integrity issue in **Feedback Engine**, please report it responsibly without disclosing exploit details in a public issue:

- **Preferred Channel:** Open a private Security Advisory on GitHub at `https://github.com/AdhityaSreenivas/Feedback_engine/security/advisories/new` (or contact the repository maintainers via GitHub if advisories are unavailable).
- **Avoid Public Exposure:** Do not attach customer feedback files, store records, API tokens, or credentials to public issues or pull requests.

## Implemented Technical Controls & Scope

For the threat model, upload limits (`50 MiB` / `100,000` rows), model artifact trust boundaries, path-traversal guards, CSV formula-injection neutralization, PII log/display masking rules, and known residual risks, see [docs/SECURITY_PRIVACY.md](docs/SECURITY_PRIVACY.md).

> Note: This repository documents technical controls verified via code review and automated regression tests (`tests/test_security_privacy.py`); it does **not** claim formal security certification or regulatory accreditation.
