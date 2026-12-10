# Common automatic prompt caching

Accepted scope: Python common input policy, reviewed model profiles, Provider Lab controls and actual bounded cache-read verification. Preserve omitted/provider_default behavior. `auto` opts Anthropic into automatic breakpoints; other reviewed providers retain implicit caching. No universal off switch, explicit cache resources, automatic extra calls, prompt padding/reordering, or cost estimates in application code.

Contract: optional PromptCacheConfig(mode=provider_default|auto, ttl_seconds, key). TTL/key require auto and verified support; unsupported or conflicting native settings fail before HTTP. Unknown/local model support remains unknown. Profile includes strategy, default activation, TTL choices, key support, minimum prefix tokens (null when request-dependent/undocumented), evidence, notes. TTL is provider retention semantics, not deletion deadline.

Usage remains authoritative: read/write tokens from native usage; input reuse fraction = read/input only when both reported and input > 0. Requested auto never implies a hit. Preserve existing Anthropic total input accounting and unavailable vs zero distinction.

Provider Lab: bidirectional JSON controls, supported TTL/key choices, unsupported values preserved visibly, loading/version guards, default/auto selector, cache preset for repeated stable prefixes, read/write/reuse metrics. Four-stage HTTP trace remains actual data.

Verification: offline actual SDK wire matrix, preflight errors and stream usage; profile and UI/API checks; bounded explicit live CLI with stable prefix, capped calls/output, no retries, no secret/full-prompt reports; report verified only on read_tokens > 0. OpenAI both transports, Anthropic, Gemini, Grok, Kimi; DeepSeek balance failures and unconfigured local reported separately. Gemini explicit cache lifecycle deferred.
