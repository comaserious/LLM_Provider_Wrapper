# Anthropic 입출력 분석

근거: https://platform.claude.com/docs/en/build-with-claude/prompt-caching (2026-12-10).

system은 별도 필드, 도구 정의는 input_schema, 결과는 user/tool_result다. thinking/redacted_thinking 원본과 서명을 메시지 단위로 재생하며 visible text에 포함하지 않는다. 입력 총량은 input_tokens + cache_read_input_tokens + cache_creation_input_tokens. 상세 하위 cache TTL 값은 다시 합산하지 않는다. 출력과 추론은 중복 합산하지 않는다. 스트림 시작 usage와 message_delta의 출력 누적값을 병합한다. max_output_tokens 또는 명시된 클라이언트 기본값이 필수다. SDK 0.125.0 synthetic fixture 검증이며 실제 모델/API 검증은 not_run.

## Live verification (2026-12-10)

Model: `claude-haiku-5-5`. Text, text streaming, tool roundtrip, streamed tool roundtrip, multi-turn continuation, and usage checks passed. Captured text fixture: `tests/fixtures/providers/live-anthropic/text.json`. [Verification report](../live-verification-2026-12-10.md). Only this model/configuration is verified; other models require onboarding checks.
