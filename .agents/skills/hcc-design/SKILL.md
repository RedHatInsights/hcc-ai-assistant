---
name: hcc-design
description: Designs changes to hcc-ai-assistant services, conversation APIs, MCP tool integration, and deployment configuration. Use before changing a service boundary or contract.
---

# Design HCC assistant changes

Use [hcc-codebase](../hcc-codebase/SKILL.md) to trace the request and configuration path. Describe affected callers, interfaces, and failure behavior before choosing a design.

- Identify the active backend and any compatibility requirements for HTTP, streaming, or A2A clients. Account for user and organization scoping, cancellation, and degraded upstream services.
- Separate authorization and identity propagation from model or tool output. Define which configured service owns each credential and which destination may receive it.
- For storage and startup changes, review migrations against existing data, restart behavior, configuration defaults, and readiness in local Compose and Clowder.
- Record behavior changes and the smallest validation plan that demonstrates them. Follow [hcc-qa](../hcc-qa/SKILL.md).
