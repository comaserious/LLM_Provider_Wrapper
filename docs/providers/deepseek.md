# deepseek 입출력 분석

공식 근거: https://api-docs.deepseek.com/guides/thinking_mode/ (확인일 2026-12-10).

OpenAI Chat transport를 사용한다. content와 reasoning_content는 별도이며 후속 assistant 메시지에서 reasoning_content와 tool_calls를 원본대로 보존한다. 공통 text에 reasoning을 섞지 않는다. prompt/completion은 기본 사용량, cache/reasoning은 상세이며 다시 합산하지 않는다. temperature/top_p가 무시되는 모델·모드는 전송 전에 거부한다. SDK 2.54.0 synthetic fixture와 HTTP 경계 도구 왕복을 검증한다. 실제 모델은 환경변수로 지정하며 live 검증은 not_run. 프로필의 m은 실제 모델 ID가 아닌 합성 테스트 식별자다.

## Live verification (2026-12-10)

Model discovery/authentication returned HTTP 200. A generation request to `deepseek-flash` returned HTTP 402 `insufficient_balance_error`. Further generation tests were not run. Captured failure: `tests/fixtures/providers/live-deepseek/error-402.json`. [Report](../live-verification-2026-12-10.md).
