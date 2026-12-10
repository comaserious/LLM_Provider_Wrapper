# Live stream implementation plan

> Execute inline with executing-plans; one fresh-context review at the end.

Goal: live provider stream inspection and cancellation with honest partial state.
Architecture: observe upstream AsyncByteStream without buffering; async producer + bounded queue to SSE StreamingResponse; fetch reader + incremental UI.
Tech: Python 3.14, FastAPI/Starlette, existing SDKs and vanilla JS; no dependencies.
Spec: ../specs/2026-12-10-live-stream-design.md (user approved recommended behavior directly).

Global constraints: preserve /api/run response compatibility, no hidden API calls/retries, keep credentials masked; unknown usage pending, partial output unvalidated.
Review focus: disconnect before first text; EOF/error after partial text; split UTF-8/SSE; cancellation/final response races; many events/tool deltas causing UI or resource growth.

- [x] 1. RED gated SDK/HTTP stream tests, close/error/usage matrix; GREEN incremental Trace and SSE endpoint with bounded queue and cleanup.
- [x] 2. RED frontend parser/state tests; GREEN live preview/timeline/tools, timings, stop/cancel/error retention, incremental panels and export.
- [x] 3. Run offline suite/build/lint/types; real provider completion and real HTTP cancellation; inspect browser controls/layout and partial UI. Record sanitized evidence and docs.
- [x] 4. One independent whole-change review; fix important findings with RED→GREEN checks, audit secrets and final diff; leave local server usable. No push/merge.

## Ledger
- Start: current main clean; approved user-selected workspace, existing stream abstractions already close SDK streams in finally. Existing Trace.response aread() and final JSON response cause buffering.
- Interfaces: Trace async callback produces envelopes consumed by streaming queue and frontend reducer; run_finished carries compatible final report. Existing buffered endpoint remains available.

- Backend RED missing stream_execute → GREEN; 10 new gated/SDK/ASGI tests include first-delta-before-tail, disconnect closes native stream, four SDK paths, preflight/origin, UTF-8 framing, midstream failure partial usage, compressed SSE (RED→GREEN). Existing /api/run stream JSON remains compatible.
- Frontend RED missing protocol → GREEN; RED intentional stop showed error banner and empty truncated completion showed waiting state → GREEN. 8 Node protocol/view tests cover real production functions without DOM dependencies. Browser reproduced stop with partial “1 —”, then immediately completed next request.
- Live matrix: OpenAI both, Anthropic, Gemini, Grok text arrived before terminal. Kimi at 160 output tokens delivered reasoning/native events but no text; one 512-token retry delivered 102 visible text events. Real HTTP client closed after first OpenAI text with no terminal event. Sanitized reports in ignored reports/stream.
- Final review: fragmented tool names and partial-pane toggle were P2; terminal tool-card/progress-label staleness were graded Important for this task because visible completion is the requested behavior. All four reproduced RED, fixed GREEN in 12 Node tests; full pytest 270 passed/2 skipped, Ruff/mypy/JS syntax passed. No deferred findings.
- Reviewer did not judge provider billing termination or paid behavior/appearance independently; actual API and browser evidence recorded separately. No claim that disconnect guarantees immediate provider billing stop.
- Browser verified real cancellation twice (partial retained, no error banner after correction), next request, forced tools and final JSON Schema; responsive 390/1440 no overflow, console clean. Paid calls total 13; no extra paid reruns for reviewed presentation fixes (covered by regression tests).
- Final artifacts: wheel/sdist build passed; candidate-source/archive secret audit passed, .env/.venv/.cache/reports excluded, new live JS assets included in sdist. Final suite 270 passed/2 skipped + 12 Node tests; Ruff, mypy, all three JS syntax checks and diff whitespace checks passed. Local server restarted from final source at 127.0.0.1:8765, final browser refreshed and prepared with streaming on, reasoning off, 256 output tokens; no console errors. Existing server real-request logs show no unhandled stream/cancel exceptions.
- Complete: accepted scope delivered; no merge/push/publication or unrequested dependency.
