# Prompt cache implementation and evidence

Spec: ../specs/2026-12-10-prompt-cache.md. Execute inline in the user-selected workspace/current branch; no merge/push.

1. RED: add public policy/profile and actual SDK wire tests plus rejection/usage tests. GREEN: implement validated config, cache registry metadata and mapper. Preserve native escape hatch on omitted/default policy.
2. RED: add profile/four-stage API integration tests. GREEN: Provider Lab policy/TTL/key controls, repeatable prefix preset and read/write/reuse metrics.
3. Add bounded explicit live probe and offline probe tests; run real requests with .env keys, at most 3 calls per selected target, 64 output tokens by default, SDK/wrapper retries disabled. Report errors/no hits truthfully; one expanded-prefix run allowed if reported minimum not met, recorded explicitly.
4. Build wheel, run full pytest, Ruff, mypy and JS syntax check; inspect desktop/mobile browser. One independent read-only whole-change review; fix important findings with regression tests. Record live evidence, usage guidance and provider onboarding checks. Audit secrets and final diff.

## Ledger
- Start: main clean; existing provider registry/usage normalization available. User explicitly authorized implementation and real cache tests.
- Decision: OpenAI legacy TTL exposes only 86400 for documented extended-retention models. in_memory has no exact seconds contract; omitted retains organization default. No guessed TTL for mini/nano/o-series.
- Policy/profile SDK matrix: initial missing public config RED → implementation GREEN; cache tests include preflight errors, defaults/native escape, unknown local and four transport stream usage.
- UI integration: missing controls RED → controls/preset/metrics GREEN; profile and actual HTTP trace agree.
- Live: OpenAI Chat/Responses, Anthropic, Gemini, Kimi repeated cache reads verified. Grok first partial hit prompted regression RED → GREEN requiring a repeated call before declaring verified; new 2-call run confirmed 7,168 cached tokens. Total paid calls 13.
- Decision: Grok max_output_tokens limits visible output, not reasoning, confirmed by official docs and real usage. Added output_limit_scope metadata and explanations; no invented total-token cap.
- DeepSeek: known HTTP402 balance block from earlier same-day generation; no repeated balance requests. Local remains unconfigured/unknown. No extended-prefix rerun needed.
- Final verification: wheel/sdist built; 260 passed, 2 skipped; Ruff, mypy (26 source files), node syntax, git diff --check passed. Credential audit passed for candidate files and built archives; ignored .env/cache/venv/reports absent from distributions and registry included.
- Browser: controls → JSON and JSON → controls, unsupported TTL preserved on model switch, key editing, desktop 1440px/four columns and mobile 390px/one column without horizontal overflow; no browser console errors. Local server left available at 127.0.0.1:8765.
- Independent read-only final review: no actionable findings. Reviewer did not repeat paid API calls or independently verify every paid TTL/key combination; this is documented scope (native mappings covered offline; default automatic policy verified live).
- Completion: all accepted scope implemented. Gemini explicit cache resources remain deferred as agreed; no merge, push, or remote publication.
