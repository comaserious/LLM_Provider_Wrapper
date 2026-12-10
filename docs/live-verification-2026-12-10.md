# 실제 API 검증 — 2026-12-10

사용자가 제공한 `.env`를 이번 검증 프로세스에서 명시적으로 읽어 실행했다. 키 값과 인증 헤더는 출력하거나 저장소에 기록하지 않았다. 라이브러리와 검증 CLI가 `.env`를 자동으로 읽는 동작은 추가하지 않았다.

## 결과

| Provider | 요청 모델 | 관찰 모델 | 인증·모델 조회 | 실제 생성 검증 |
|---|---|---|---|---|
| OpenAI | gpt-5.4-mini | gpt-5.4-mini-2026-03-17 | 200 | 6개 시나리오 통과 |
| Anthropic | claude-haiku-5-5 | claude-haiku-5-5 | 200 | 6개 시나리오 통과 |
| Gemini | gemini-3.1-flash-lite | gemini-3.1-flash-lite | 200 | 6개 시나리오 통과 |
| Grok | grok-4.7 | grok-4.7 | 200 | 6개 시나리오 통과 |
| Kimi | kimi-k3.1-pro | kimi-k3.1-pro | 200 | 6개 시나리오 통과 |
| DeepSeek | deepseek-flash | 생성 응답 없음 | 200 | HTTP 402, insufficient_balance_error |

6개 시나리오는 일반 텍스트, 텍스트 스트리밍, 함수 도구 왕복, 스트리밍 함수 도구 왕복, 직렬화한 이전 메시지를 사용하는 다중 대화, 기본 사용량 확인이다. 도구는 부작용 없는 가짜 weather 결과를 사용했다. 스트림 인자 조립과 최종 메시지의 블록 인덱스도 확인했다.

DeepSeek는 인증과 모델 목록 조회에는 성공했지만 생성이 잔액 부족으로 거절됐다. 같은 계정으로 다른 시나리오를 반복 호출하지 않았다. 충전 후 실제 생성·스트리밍·도구 왕복을 다시 검증해야 하며, 현재 DeepSeek를 실제 생성 검증 완료로 표시하지 않는다.

로컬 모델 서버는 이번에 실행하지 않았다. `.env`에 있는 Mistral·Doubao·GLM·Fireworks 키는 현재 구현된 6개 Provider 범위 밖이므로 사용하지 않았다. 표의 성공은 지정한 모델·API·설정 조합에 대한 결과이며 공급사 전체 모델의 지원 보장이 아니다.

## 발견한 문제와 수정

1. **Gemini 키 이름:** `GOOGLE_API_KEY`가 있어도 `GEMINI_API_KEY`만 찾던 래퍼를 수정했다. 명시적 config.api_key, GEMINI_API_KEY, GOOGLE_API_KEY 순서로 사용한다. 테스트 프로필과 실제 검증 preflight도 같은 별칭을 인식한다.
2. **OpenAI·Kimi 캐시 쓰기:** input/prompt token details의 cache_write_tokens를 공통 상세 필드에 보존한다. 보고된 0은 None으로 바꾸지 않는다.
3. **Anthropic 추론 토큰:** output_tokens_details.thinking_tokens를 reasoning_tokens로 보존한다. 출력 총량에 다시 더하지 않는다.

실제 응답으로 실패하는 재생 테스트를 먼저 작성한 뒤 수정했다. 0뿐 아니라 2처럼 양수인 상세값도 합계에 중복 합산되지 않는지 합성 경계 테스트로 확인했다. 수정 후 OpenAI·Anthropic·Kimi에서 짧은 실제 응답을 다시 받아 상세 필드가 보존됨을 확인했고, 표준 검증 CLI에서도 GOOGLE_API_KEY로 Gemini 연결이 성공했다.

## 사용량과 한계

- 모델 목록 조회를 제외한 실제 생성 시도는 총 50회다. 도구 후속 요청과 수정 후 재확인도 포함한다.
- 확인된 총 사용량은 18,421토큰이다. 보고된 입력·출력 합계이며 캐시·추론 상세를 다시 더하지 않았다.
- 사용량을 확인할 수 없는 시도는 DeepSeek의 402 응답 1회다. 이를 0토큰이나 무료로 단정하지 않는다.
- 토큰 수는 청구 금액이 아니다. 공급사별 단가·캐시·서비스 등급에 따른 비용 계산은 수행하지 않았다.
- 프롬프트 문장의 정확한 일치나 모델 품질을 평가한 것은 아니다. API 요청·응답·사용량·대화 연속성의 계약을 검증했다.

## 재현 자료

- `tests/profiles/live-*.yaml`: 실제로 검증한 모델의 명시적 프로필.
- `tests/fixtures/providers/live-*/text.json`: 짧은 실제 응답의 정제본. metadata.origin은 captured다.
- `tests/expected/live-*/text.json`: 별도로 확인한 요청 및 공통 결과 기대값.
- `tests/fixtures/providers/live-deepseek/error-402.json`: 정제한 실제 잔액 부족 응답.
- `tests/replay/test_live_compatibility.py`: 별칭, 상세 사용량, 실제 응답 재생, 402 재시도 방지 테스트.

응답 ID와 암호화·서명 상태를 제거한 필드는 metadata.redacted_fields에 표시했다. 이 fixture는 오프라인 변환 검증용이며 원본 서명의 실서버 유효성을 재현하지 않는다. 실제 도구 왕복은 정제 전 원본 상태를 사용해 별도로 검증했다. 전체 개발용 수집 자료는 Git에서 제외한 `reports/live-2026-12-10/`에 남아 있다.

일반 오프라인 테스트는 네트워크를 차단하며 실제 API 검증으로 자동 승격하지 않는다. 실측 프로필은 명시적인 `--run-live` 또는 검증 CLI의 `--live`로만 다시 실행한다.
