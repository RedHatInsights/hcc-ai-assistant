---
name: hcc-debug
description: Diagnoses hcc-ai-assistant startup, proxy, conversation, MCP discovery, and embedding failures using repository entry points and sanitized evidence.
---

# Debug HCC assistant failures

Use [hcc-codebase](../hcc-codebase/SKILL.md) to locate the first failing boundary. Capture the selected backend, failing operation, status, and relevant service logs. Keep identities, bearer tokens, model credentials, and request contents out of logs.

- For startup and readiness failures, compare local and Clowder settings, migration results, and service probes in startup order.
- For tool failures, check whether the tool was discovered, selected, and invoked. Check configured destinations, identity requirements, vector-store health, and the keyword fallback separately.
- For conversation failures, check proxy routing, identity and conversation scope, upstream status, and stream termination. Reproduce with local fixtures and validate the fix using [hcc-qa](../hcc-qa/SKILL.md).
