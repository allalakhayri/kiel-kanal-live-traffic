# ADR-0013: AI assistant as an api module with read-only tools over the query service

- **Status:** Proposed (for review)
- **Date:** 2026-12-10
- **Related:** FR-AI-1..3, R8, R12, PR 33–35, [06-ai-assistant](../architecture/06-ai-assistant.md)

## Context

The assistant must answer only from backend data, never query arbitrary tables, and degrade
gracefully. The brief asks for "a separate capability built on top of the backend API". The
question is whether "separate" means a separate process.

## Decision

- Implement the assistant as the `assistant` package in `api`, depending **only** on
  `TrafficQueryService` (the same service the REST controllers use). This is enforced by an
  architecture test.
- Spring AI `ChatClient` with `@Tool`-annotated, read-only, bounded tools; JDBC chat memory;
  a deterministic groundedness guard; a feature flag (`kct.assistant.enabled`).
- Provider abstraction via Spring AI. The default model is configured (Claude Opus 5.5); the model
  choice belongs to the owner and is a configuration change.
- The assistant's guarantee comes from its **capability surface** (tools), not from the network
  topology. A separate service calling REST would expose the same surface with one more hop.

## Alternatives considered

| Alternative | Pros | Cons | Why not chosen |
|-------------|------|------|----------------|
| Separate `assistant` service calling the public REST API | Literal "on top of the API". Isolates the LLM key and LLM latency. Independent scaling. | One more deployable, auth between services, duplicated DTOs | Not needed at this scale. The extraction path is documented. |
| Text-to-SQL tool | Flexible | Fabrication risk, injection risk, data exposure | Violates the requirement |
| RAG over documents | Useful for static FAQs | Data is live and structured, not documents | Wrong fit. Could later serve canal rules FAQs. |

## Consequences

- Positive: minimal infrastructure, a single source of query logic, a strong grounding story.
- Negative: LLM latency shares the api's resources (mitigated by virtual threads, timeouts and
  bulkheads); the LLM key lives in the api pod.

## Revisit when

- Assistant traffic affects API latency, or key isolation is required, so extract it.
- Multiple LLM-based features appear (consider an internal "AI gateway" module).
