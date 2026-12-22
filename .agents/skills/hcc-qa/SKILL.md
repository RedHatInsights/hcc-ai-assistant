---
name: hcc-qa
description: Selects and runs hcc-ai-assistant service and integration validation for Python, Compose, and Clowder changes.
---

# Validate HCC assistant changes

Use the commands in [CLAUDE.md](../../../CLAUDE.md), [testing guidelines](../../../docs/testing-guidelines.md), and the [agent-service README](../../../agent-service/README.md).

- Run root tests with explicit paths `python -m pytest test_entrypoint.py test_migrations.py`. Run embedding and MCP discovery tests from their own directories so their identically named modules stay isolated. Run agent-service tests with its locked uv project.
- Check the affected success and failure paths. Include unauthenticated or differently scoped callers for authorization changes, cancellation for streaming changes, and upstream or vector-store failure for discovery changes.
- Use mocks and test configuration for unit tests. For Compose or Clowder changes, verify startup order and readiness on the applicable environment. Report which checks ran and which still need live services.
