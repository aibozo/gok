# Improvement Pipeline

This document outlines a repeatable playbook to add features with minimal regressions.
- Define success metrics and owners.
- Design with an ADR.
- Build with flags; wire into evaluators (run `make evals`).
- Land behind CI gates; expand rollout as metrics hold.
