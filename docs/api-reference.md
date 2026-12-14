# HCC AI Assistant API reference

## Addresses and authentication

Use the base URL below plus the path in the endpoint table. These are the application's contracts; gateway access and deployed configuration can differ by environment.

| Environment | Agent API base URL |
| --- | --- |
| Stage gateway | `https://console.stage.redhat.com/api/ai-assistant` |
| Local reverse proxy | `http://127.0.0.1:8000/api/ai-assistant` |

For **protected stage requests**, send `Authorization: Bearer <stage access token>`. Use an approved token for the intended environment and user; a service token alone does not establish end-user authorization. The gateway authenticates the token and supplies the trusted `x-rh-identity` header to the backend. Do not construct that header for stage. No Google API key, Vertex credentials, or database password belongs in a client request.

Locally, the reverse proxy forwards headers; it is **not** the identity gateway. A bearer token by itself does not establish a local user. The offline [agent tests](../agent-service/test_turn.py) use synthetic `User` identities only. The backend requires `org_id`, `user.user_id`, and `user.username` and scopes conversations to the organization and user ID. Do not expose this backend directly to untrusted callers.

| Method and path (relative to base) | Input | Success output | Authentication |
| --- | --- | --- | --- |
| `POST /v1/query` | Console turn JSON | One JSON answer with conversation ID and usage | Protected |
| `POST /v1/streaming_query` | Same console turn JSON | Stream of `start`, `token`, `end` records | Protected |
| `GET /v1/conversations` | No body or required query parameters | IDs of the caller's saved conversations | Protected |
| `GET /.well-known/agent-card.json` | No body | Agent Card JSON | Public discovery; no credentials required |
| `POST /a2a` | A2A 1.0 JSON-RPC envelope | Direct text message or RPC error | Protected; also send `A2A-Version: 1.0` |
| `GET /readiness` | No body | `{"ready":true}` from the agent | No backend identity check; gateway policy applies |

Both A2A routes are opt-in: when `A2A_PUBLIC_URL` is unset or empty at startup, neither route is registered (`404`). Its value is the externally reachable **HTTPS invocation URL**, not the discovery URL.

### Reading the schemas

The schemas below use TypeScript notation to describe **JSON on the wire**, not client SDK classes. Fields are required unless marked `?`; an optional field is not nullable unless its type includes `null`. A quoted literal is the actual value, `T[]` is an array of `T`, and `|` means one of the listed types. Shared types:

```ts
type UUID = string;       // JSON string in UUID format
type Integer = number;    // JSON number without a fractional part
type EmptyObject = Record<string, never>;
type ToolCall = { server_name: string; tool_name: string };
```

## Console queries

Send `Content-Type: application/json` for both query endpoints. Extra fields are rejected.

| Body field | Required? | Type, default and meaning |
| --- | --- | --- |
| `query` | Yes | String containing the new question. |
| `conversation_id` | No | UUID string. Omit or send `null` for a new conversation. For a follow-up, send the ID from the previous response as the same user. |
| `provider` | No | `"google-vertex"` or `null` (default). |
| `model` | No | String or `null` (default). Accepted for console compatibility; the server uses its configured model, not a per-request override. |
| `media_type` | No | Only `"application/json"` (default). |
| `generate_topic_summary` | No | Only `false` (default). |

**Request schema for both POST endpoints; success response schema for `/v1/query`:**

```ts
type TurnRequest = {
  query: string;
  conversation_id?: UUID | null;        // default: null (new conversation)
  provider?: "google-vertex" | null;    // default: null
  model?: string | null;                // default: null
  media_type?: "application/json";      // default: "application/json"
  generate_topic_summary?: false;       // default: false
};

type QueryResponse = {
  conversation_id: UUID;
  response: string;
  input_tokens: Integer;
  output_tokens: Integer;
  truncated: false;
  rag_chunks: [];
  referenced_documents: [];
  tool_calls: ToolCall[];
  tool_results: [];
  available_quotas: EmptyObject;
};
```

`[]` above means the current implementation always returns an empty array. In contrast, `tool_calls` can be populated.

**First turn, stage:** These examples assume `STAGE_TOKEN` is already set in your shell. Omit `--proxy` and `--noproxy` if your environment does not require the corporate Squid proxy.

```sh
BASE='https://console.stage.redhat.com/api/ai-assistant'
SQUID='http://squid.corp.redhat.com:3128'
curl -sS --proxy "$SQUID" --noproxy '' "$BASE/v1/query" \
  -H "Authorization: Bearer ${STAGE_TOKEN}" -H 'Content-Type: application/json' \
  --data '{"query":"Where do I manage console notifications?"}'
```

**`200` response** (illustrative text and token counts):

```json
{
  "conversation_id": "550e8400-e29b-41d4-a716-446655440000",
  "response": "Open the Notifications settings in the console.",
  "input_tokens": 120, "output_tokens": 12, "truncated": false,
  "rag_chunks": [], "referenced_documents": [], "tool_calls": [],
  "tool_results": [], "available_quotas": {}
}
```

`tool_calls` records `server_name` and `tool_name` when tools are called. A topic refusal is a normal answer containing the configured refusal text, not an authentication error. To continue, use the **actual returned UUID**:

```json
{"query":"Who can change those settings?","conversation_id":"550e8400-e29b-41d4-a716-446655440000"}
```

**Streaming:** Send the same POST body to `/v1/streaming_query`; add `-N` to curl to show chunks as they arrive. The response media type is `application/json; charset=utf-8`, but the body is **not one JSON document**. Read each `data: ` line as one JSON record; records are separated by a blank line. Example:

```text
data: {"event":"start","data":{"conversation_id":"550e8400-e29b-41d4-a716-446655440000"}}

data: {"event":"token","data":{"id":0,"token":"Open Notifications."}}

data: {"event":"end","data":{"referenced_documents":[],"truncated":false,"input_tokens":120,"output_tokens":12,"tool_calls":[]},"available_quotas":{}}

```

**`/v1/streaming_query` response schema:** Each `data:` line contains one `StreamRecord`, not an array of records.

```ts
type StreamRecord =
  | { event: "start"; data: { conversation_id: UUID } }
  | { event: "token"; data: { id: Integer; token: string } }
  | { event: "end"; data: {
        referenced_documents: []; truncated: false; input_tokens: Integer;
        output_tokens: Integer; tool_calls: ToolCall[];
      }; available_quotas: EmptyObject };
```

Append the `data.token` strings in order. `end` is emitted after history is saved. A connection closing without `end` is not confirmation of a completed turn.

**Listing conversations:** `GET /v1/conversations` returns `{"conversations":[{"conversation_id":"550e8400-e29b-41d4-a716-446655440000"}]}` or `{"conversations":[]}`. It does not return message history. There is **no single-conversation details, update, or delete endpoint**. Supplying `conversation_id` to a query resumes a chat; it does not retrieve a transcript.

```ts
// GET /v1/conversations: no request body or query parameters required
type ConversationsResponse = { conversations: { conversation_id: UUID }[] };
```

## A2A discovery and messages

Fetch the public card without a bearer token or session cookie. From a network that requires the stage Squid proxy:

```sh
curl -sS --proxy "$SQUID" --noproxy '' "$BASE/.well-known/agent-card.json" \
  -H 'Accept: application/json'
```

The card describes the agent and version, text input/output modes, the `console-assistance` skill and examples, bearer security requirements, and `supportedInterfaces`. Select the `JSONRPC` entry with `protocolVersion: "1.0"`. Use its `url` after confirming it belongs to the expected trusted gateway. Discovery does not invoke the model or authorize a later POST.

**Card schema** (no request body; fields relevant to this agent's discovery contract):

```ts
type AgentCardResponse = {
  name: string; description: string; version: string; // application version
  supportedInterfaces: { url: string; protocolBinding: "JSONRPC"; protocolVersion: "1.0" }[];
  capabilities: { streaming?: boolean; pushNotifications?: boolean; extendedAgentCard?: boolean };
  defaultInputModes: "text/plain"[]; defaultOutputModes: "text/plain"[];
  skills: { id: string; name: string; description: string; tags: string[]; examples: string[] }[];
  securitySchemes: { bearer: { httpAuthSecurityScheme: { scheme: "bearer" } } };
  securityRequirements: { schemes: { bearer: { list?: string[] } } }[];
};
```

**Invocation:** For the stage URL advertised as `$BASE/a2a`, send:

```sh
curl -sS --proxy "$SQUID" --noproxy '' "$BASE/a2a" \
  -H "Authorization: Bearer ${STAGE_TOKEN}" -H 'Content-Type: application/json' \
  -H 'A2A-Version: 1.0' \
  --data '{"jsonrpc":"2.0","id":"rpc-1","method":"SendMessage","params":{"message":{"messageId":"msg-1","role":"ROLE_USER","parts":[{"text":"Where do I manage console notifications?"}]}}}'
```

Send a JSON-RPC request `id`, method `SendMessage`, and `params.message` with a new `messageId`, `role: "ROLE_USER"`, and one or more text parts. The combined text must be nonblank; part `mediaType`, if specified, must be `text/plain`. No files, data parts or task ID are needed or supported for a new turn.

**`POST /a2a` request and response schemas** (the direct-message profile implemented here; see the [A2A 1.0 specification](https://a2a-protocol.org/v1.0.0/specification/) for the full protocol):

```ts
type RpcId = string | Integer; // correlates one request and response, not a conversation
type TextPart = { text: string; mediaType?: "text/plain" };
type SendMessageRequest = {
  jsonrpc: "2.0"; id: RpcId; method: "SendMessage";
  params: { message: {
    messageId: string; role: "ROLE_USER"; contextId?: string;
    parts: [TextPart, ...TextPart[]];
  } };
};
type SendMessageSuccess = {
  jsonrpc: "2.0"; id: RpcId;
  result: { message: {
    messageId: string; role: "ROLE_AGENT"; contextId: string;
    parts: [{ text: string }]; metadata?: { hccOutcome: "policy_blocked" };
  } };
};
type RpcFailure = {
  jsonrpc: "2.0"; id: RpcId | null;
  error: { code: Integer; message: string; data?: unknown };
};
type SendMessageResponse = SendMessageSuccess | RpcFailure;
```

A policy refusal is `SendMessageSuccess` with refusal text and `metadata.hccOutcome`, not `RpcFailure`. Authentication can fail at HTTP level before either envelope exists.

```json
{
  "jsonrpc":"2.0", "id":"rpc-1",
  "result":{"message":{"messageId":"reply-1","role":"ROLE_AGENT","contextId":"ctx-1",
    "parts":[{"text":"Open the Notifications settings in the console."}]}}
}
```

For follow-ups, send `params.message.contextId` from the reply, a new `messageId`, and the new question. You may also supply your own opaque initial context ID (nonblank, no NUL, at most 512 UTF-8 bytes). **`contextId` is not the console `conversation_id`.** HCC maps the context to stored history per authenticated owner; clients need not resend the transcript. A topic refusal is a direct reply with `result.message.metadata.hccOutcome: "policy_blocked"` (HCC-specific).

There are no trackable tasks: `ListTasks` returns an empty list; `GetTask` and `CancelTask` report task-not-found. A2A streaming, subscriptions, extended cards, and push notifications are unsupported. Console streaming is separate.

## Errors and health

```ts
type AgentReadinessResponse = { ready: true }; // prefixed GET /readiness; no request body
type HttpDetailError = { detail: string };     // explicit backend HTTP errors
type ValidationErrorResponse = { detail: {
  loc: (string | Integer)[]; msg: string; type: string; input?: unknown; ctx?: Record<string, unknown>;
}[] }; // FastAPI 422; additional diagnostic fields may be present
```

The unprefixed proxy probes described below return plain text, not `AgentReadinessResponse`. Gateway and unhandled server errors need not use either JSON error schema.

| Signal | Meaning |
| --- | --- |
| HTTP `401` / `403` at the gateway | Missing, invalid or expired credentials, or insufficient access, depending on gateway policy. |
| HTTP `401` / `400` from a protected backend route | Missing trusted identity / invalid identity encoding, type or claims. Console errors normally have a JSON `detail` field. |
| HTTP `422` | Console request validation failed, for example an invalid UUID, missing `query`, or unknown field. |
| HTTP `404` | Unknown or inaccessible console conversation, absent route, or A2A disabled. |
| HTTP `409` | Concurrent update to the same console conversation during a non-streaming turn. |
| JSON-RPC `error` instead of `result` | Check the body even on HTTP `200`. Examples: `-32602` invalid parameters, `-32005` unsupported content, `-32004` unsupported operation, `-32001` unknown task, `-32603` internal failure. |
| HTTP `5xx` | Gateway, backend or dependency failure. Record the timestamp, HTTP status and available request ID; do not share bearer tokens or identity headers. |

**Proxy probes** use the origin **without** `/api/ai-assistant`, e.g. `http://127.0.0.1:8000/liveness`. `GET /liveness` returns `200` with `OK` if the proxy is running. `GET /readiness` returns `200` with `OK` if the backend readiness check succeeds, or `503` with `Backend not ready` if it is unreachable by connection error or returns non-200. Neither probe accepts a body or requires identity at the proxy. The **prefixed** `/api/ai-assistant/readiness` is forwarded to the agent and returns JSON. Readiness does not test Vertex inference or downstream tools. A proxied API request can return `502 Backend unavailable` if the proxy cannot connect to the backend.

## Internal service APIs

These are service-to-service interfaces, **not** paths under the console gateway base. Do not send a stage bearer token directly to these ports. Access should be restricted to the service network; they do not implement the console `User` authentication contract.

| Embedding service (port 8002) | Input | Output |
| --- | --- | --- |
| `GET /` | None | Service, version, model, vector backend and endpoint inventory |
| `GET /health` | None | `status`, `embedding_model_loaded`, `pgvector_connected`, `model` |
| `POST /v1/embeddings` | JSON `input`: string array; optional `model` (default `sentence-transformers/all-mpnet-base-v2`) | `data` with `index` and float `embedding` per input, plus `model` and `usage` |
| `POST /v1/vector_io/insert` | JSON `vector_store_id`, `documents` (each with `document_id`, `content`, `metadata`), and corresponding `embeddings` | `status`, `inserted` count |
| `POST /v1/vector_io/query` | JSON `vector_store_id`, `query` (embedding vector), optional `k` (default 10) | `results` with `document_id`, `score`, `content`, `metadata` |
| `GET /v1/vector_io/stores` | None | `stores` collection |
| `DELETE /v1/vector_io/store/{vector_store_id}` | Store ID in path | `status`, `deleted` store ID |

**Internal HTTP schemas:** All POST bodies are JSON. GET and DELETE have no request body. `Vector` contains numbers (768 dimensions for the configured model/store); `metadata` is an object with arbitrary JSON values.

```ts
type Vector = number[];
type VectorDocument = { document_id: string; content: string; metadata: Record<string, unknown> };
type EmbeddingServiceInfo = {
  service: string; version: string; description: string; model: string;
  vector_backend: string; endpoints: Record<string, string>;
}; // GET /
type EmbeddingHealth = {
  status: "healthy" | "degraded"; embedding_model_loaded: boolean; pgvector_connected: boolean; model: string;
}; // GET /health
type EmbeddingsRequest = { input: string[]; model?: string }; // input must be nonempty
type EmbeddingsResponse = { data: { embedding: Vector; index: Integer }[]; model: string; usage: { total_tokens: Integer } };
type InsertRequest = { vector_store_id: string; documents: VectorDocument[]; embeddings: Vector[] }; // same counts
type InsertResponse = { status: "success"; inserted: Integer };
type VectorQueryRequest = { vector_store_id: string; query: Vector; k?: Integer }; // k defaults to 10
type VectorQueryResponse = { results: (VectorDocument & { score: number })[] };
type StoresResponse = { stores: { id: string; count: Integer; metadata: { dimension: Integer } }[] };
type DeleteStoreResponse = { status: "success"; deleted: string }; // deleted is the store ID
```

MCP discovery (port 8001) provides `GET /health` (JSON service/index status) and `/mcp` (Streamable HTTP MCP, not a console query endpoint). Use an MCP client to list or call the following tools; their returned content is text, including serialized results where applicable:

| Tool | Arguments | Result |
| --- | --- | --- |
| `search_mcp_tools` | `query` string, optional `limit` (10) | Matching tools and search method |
| `list_all_capabilities` | Optional `server_name` | Capability listing and last refresh |
| `get_tool_schema` | `tool_name` string, optional `server_name` | Tool schema or not-found message |
| `recommend_tools` | `task` string, optional `limit` (5) | Recommended tools or no-match message |

**MCP schemas:** `GET /health` takes no body. For `/mcp`, the four argument shapes below are the `arguments` object of an MCP `tools/call` request, not standalone HTTP POST bodies. The SDK wraps the returned string in a text content block.

```ts
type DiscoveryHealth = {
  status: "healthy"; total_capabilities: Integer; last_refresh: string; // ISO timestamp
  server: "mcp-discovery-service"; protocol: "mcp";
};
type SearchToolsArgs = { query: string; limit?: Integer };
type ListCapabilitiesArgs = { server_name?: string | null };
type GetToolSchemaArgs = { tool_name: string; server_name?: string | null };
type RecommendToolsArgs = { task: string; limit?: Integer };
type DiscoveryToolResult = { content: { type: "text"; text: string }[]; isError?: boolean };
```

See the [embedding service](../embedding-service/README.md) and [MCP discovery service](../mcp-discovery-service/README.md) for service configuration and usage.