---
name: Feature Request
about: Propose an improvement or Round 2 readiness enhancement for Feedback Engine
title: "[Feature]: "
labels: enhancement
---

## Problem Statement

Which operational, statistical, UI, or evaluation workflow gap does this address?

## Proposed Approach

Describe the minimal, schema-safe change. Note whether this touches frozen Level 1 modules (`anomaly/`, `policy/`, `dedup/`, `routing/`).

## Acceptance Criteria & Constraints

- [ ] Respects `RawRecord.raw_text` immutability and synthetic-vs-real provenance separation
- [ ] Keeps PyTorch / MuRIL strictly optional (`[muril]`)
- [ ] Includes targeted pytest coverage
