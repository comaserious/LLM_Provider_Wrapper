# Provider Lab real-time streaming

User accepted the recommended real-time approach and explicitly requested implementation, live answer, event timeline, stop button, and actual stream verification. Existing four-stage trace, provider selection, both OpenAI transports, reasoning/cache/structured output remain supported.

Approaches: replay buffered events is cheaper but cannot show actual arrival or cancellation. Selected: forward real events immediately from FastAPI to fetch streaming POST, observing upstream bytes without reading ahead. Keep existing /api/run JSON endpoint compatible and add /api/run/stream for live execution.

Protocol: SSE JSON envelopes (monotonic sequence and elapsed_ms): run_started, native_request, native_response (headers), native_event, common_event, run_finished. Request/response capture stays actual HTTP data with existing redaction; raw and common events are not assumed one-to-one. Final envelope includes exportable report, elapsed and first_text_ms. No hidden calls or retries.

Screen: visible live answer above four panels, elapsed/first-text timings, incremental tool-call argument cards (never execute tools), expandable ordered timeline with raw/common details, explicit waiting/receiving/completed/error/cancelled states. Bounded timeline DOM and batched repaint prevent large JSON re-highlighting per chunk; complete report remains exportable. Existing four panels receive live trace and final normalized response.

Usage: use reported usage events only. Pending is not zero and chunks are not tokens. Partial/interrupted usage is labeled incomplete; cache zero/null remain distinct. Partial JSON is unvalidated until final structured-output validation. No fabricated reasoning text, progress percentage, or terminal success when EOF lacks completion.

Cancellation: AbortController closes browser response; Starlette disconnect cancellation cancels the producer and closes SDK and underlying HTTP stream. Preserve text/tools/events already received, allow immediate next run and export partial report. Closing transport cannot guarantee that provider-side work/billing instantly stops.

Tests: gated async native stream must deliver first delta before release of completion; all four SDK transport fixtures; upstream close on disconnect/early-close; Unicode/SSE framing and redaction; partial error and preflight rejection; tool/usage/schema behavior; frontend protocol/state tests, browser desktop/mobile, bounded real provider streaming and real HTTP cancel. No keys in reports/artifacts.
