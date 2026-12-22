---
name: hcc-implement
description: Implements changes in hcc-ai-assistant using its Python service boundaries and established configuration, typing, and testing conventions.
---

# Implement HCC assistant changes

Start with [hcc-codebase](../hcc-codebase/SKILL.md) and the conventions in [AGENTS.md](../../../AGENTS.md).

- Change the owning service and keep its public schema, identity checks, and error contract consistent with callers. Preserve async I/O, timeouts, and cleanup.
- Update each affected configuration entry point and its documentation when a setting or deployment contract changes. Use fixtures or mocks for credentials, identity, and external services.
- Exercise the affected public entry point and error paths using [hcc-qa](../hcc-qa/SKILL.md).
