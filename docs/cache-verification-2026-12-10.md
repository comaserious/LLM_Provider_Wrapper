# 실제 캐시 검증 · 2026-12-10

실제 .env 자격증명으로 공통 `prompt_cache={"mode":"auto"}`를 사용했습니다. SDK/라이브러리 재시도 없이 같은 입력을 순차 반복했습니다. 아래 수치는 제공자가 보고한 사용량이며 합성 fixture 결과가 아닙니다.

| 제공자 / API | 요청 모델 | 호출 수 | 마지막 입력 토큰 | 읽기 토큰 (첫 회 → 마지막) | 쓰기 토큰 (첫 회 → 마지막) | 재사용률 |
|---|---|---:|---:|---:|---:|---:|
| openai / openai_responses | gpt-5.4-mini | 2 | 5996 | 0 → 5888 | 0 → 0 | 98.2% |
| openai / openai_chat | gpt-5.4-mini | 2 | 5995 | 0 → 5888 | 미제공 → 미제공 | 98.2% |
| anthropic / anthropic_messages | claude-haiku-5-5 | 2 | 3996 | 0 → 3992 | 3992 → 0 | 99.9% |
| gemini / gemini_native | gemini-3.1-flash-lite | 2 | 6550 | 미제공 → 4074 | 미제공 → 미제공 | 62.2% |
| grok / openai_responses | grok-4.7 | 2 | 7203 | 1152 → 7168 | 미제공 → 미제공 | 99.5% |
| kimi / openai_chat | kimi-k3.1-pro | 2 | 6080 | 미제공 → 5888 | 5888 → 0 | 96.8% |

전부 마지막 응답에서 read > 0으로 확인했습니다. Grok은 최초 별도 1회에도 1,152 읽기 토큰이 보고되어 새로운 고정 입력으로 2회 반복을 추가했고, 7,168 토큰 재사용을 확인했습니다. 따라서 Grok 실제 총 호출은 3회, 전체 실제 호출은 13회입니다. 첫 회의 부분 적중만으로 테스트 입력 전체가 캐시됐다고 판단하지 않았습니다.

요청한 max_output_tokens는 모두 64입니다. Grok의 첫 별도 요청은 output 438 / reasoning 418, 반복 검증은 output 37 / reasoning 36 및 output 475 / reasoning 448을 보고했습니다. Grok의 한도는 표시 답변에 적용되며 추론까지 포함한 총 토큰 상한이 아닙니다. 이 차이를 모델 프로필·화면·CLI 보고서·사용법에 반영했습니다.

Anthropic은 80행 참조 입력, 나머지는 220행 참조 입력을 사용했습니다. 캐시 검증 전용 입력이며 일반 라이브러리 요청을 자동으로 늘리지 않습니다. Gemini 최초 cache_read 미제공은 0으로 바꾸지 않았습니다. OpenAI Responses의 write 0과 Chat의 write 미제공도 구분했습니다.

DeepSeek는 앞선 같은 날짜 실제 생성 테스트에서 HTTP 402 insufficient_balance_error로 차단되어 이번 유료 반복 테스트를 재시도하지 않았습니다. 캐시 요청 매핑과 prompt_cache_hit_tokens 정규화는 오프라인 SDK 경계에서 검증했습니다. 로컬 서버는 미설정이므로 실측하지 않았으며 지원 unknown을 유지합니다.

캐시는 best effort이며 다른 모델·조직·프롬프트의 적중을 보장하지 않습니다. 이번 실측은 기본 자동 정책이며 모든 TTL 조합의 유료 검증을 의미하지 않습니다. TTL/키 변환과 지원되지 않는 옵션의 사전 오류, 일반/스트림 usage는 별도의 오프라인 테스트로 검증했습니다.

사용 환경: Python 3.14.10, openai 2.54.0, anthropic 0.125.0, google-genai 1.75.0.

원본 요청 ID·usage·요청 해시가 포함된 정제 JSON은 `.gitignore` 대상 `reports/cache/`에 보관합니다. 키·전체 프롬프트는 보고서에 기록하지 않습니다. 재실행은 [공통 캐시 사용법](prompt-cache.md)의 명시적 CLI를 사용하세요.
