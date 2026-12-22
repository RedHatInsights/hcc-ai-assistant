---
name: hcc-codebase
description: Maps hcc-ai-assistant runtime boundaries, ownership, and service entry points. Use when tracing requests or planning cross-service changes.
---

# HCC assistant codebase

Read [AGENTS.md](../../../AGENTS.md) for the repository map and [architecture guidelines](../../../docs/architecture-guidelines.md) for runtime boundaries. Check those descriptions against the current entry points and deployment settings.

- Trace portal requests through `proxy.py` to the selected conversation backend. The Pydantic AI implementation and A2A contract are in [agent-service](../../../agent-service/README.md). Use the LightSpeed and llama-stack templates when inspecting the legacy path.
- Trace capability discovery through `mcp-discovery-service/main.py` and `mcp_server.py`. The embedding service supplies semantic indexing and search. Check fallback behavior and the distinction between discovery and invocation.
- Trace startup, shutdown, and database setup through `entrypoint.py` and `migrations.py`. Confirm active backend, probes, secrets, and service configuration against the [deployment guidelines](../../../docs/deployment-guidelines.md) and `config/clowdapp.yaml`.
