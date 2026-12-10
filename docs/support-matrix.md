# 지원 및 검증 현황

검증일: 2026-12-10. Python 3.14.10. 합성 fixture와 실제 응답을 정제한 captured fixture를 구분한다. `m`은 기존 합성 프로필의 모델 ID이며 `live-*` 프로필은 아래에서 실제 검증한 모델을 명시한다. 자세한 시나리오와 수정 내역은 [실측 검증 기록](live-verification-2026-12-10.md)에 있다.

| 프로필 | transport | 공식 규격 분석 | SDK 경계 재생 | 대화 상태/도구 변환 | 실제 모델/서버 |
|---|---|---|---|---|---|
| openai | Responses | [분석](providers/openai.md) | passed (synthetic/captured) | passed (일반/스트리밍 도구 왕복) | gpt-5.4-mini → gpt-5.4-mini-2026-03-17: passed |
| grok | Responses | [분석](providers/grok.md) | passed (synthetic/captured) | passed (일반/스트리밍 도구 왕복) | grok-4.7: passed |
| anthropic | Messages | [분석](providers/anthropic.md) | passed (synthetic/captured) | passed (일반/스트리밍 도구 왕복) | claude-haiku-5-5: passed |
| gemini | Gemini native | [분석](providers/gemini.md) | passed (synthetic/captured) | passed (일반/스트리밍 도구 왕복) | gemini-3.1-flash-lite: passed |
| deepseek | Chat | [분석](providers/deepseek.md) | passed (synthetic + captured 402) | 합성 왕복 통과; 실서버는 잔액 부족으로 미검증 | deepseek-flash: HTTP 402 insufficient_balance_error |
| kimi | Chat | [분석](providers/kimi.md) | passed (synthetic/captured) | passed (일반/스트리밍 도구 왕복) | kimi-k3.1-pro: passed |
| local-generic | Chat | [분석](providers/local-generic.md) | passed (synthetic) | 공용 어댑터 재생; 실제 모델 추가 검증 필요 | not_run |
| ollama | Chat | [분석](providers/ollama.md) | passed (synthetic) | 공용 어댑터 재생; 실제 모델 추가 검증 필요 | not_run |
| vllm | Chat | [분석](providers/vllm.md) | passed (synthetic) | 공용 어댑터 재생; 실제 모델 추가 검증 필요 | not_run |
| lmstudio | Chat | [분석](providers/lmstudio.md) | passed (synthetic) | 공용 어댑터 재생; 실제 모델 추가 검증 필요 | not_run |

기능의 supported 선언과 검증의 passed는 별개다. 실제 통과도 표의 모델·설정 조합에 한정하며 임의의 다른 모델에 대한 지원 보장이 아니다. 모델/API/SDK/서버 또는 도구 파서가 변경되면 분석과 관련 테스트를 다시 실행한다.

기본 개발 도구: `.venv/bin/python -m tools.provider_probe --profile tests/profiles/openai.yaml` (replay). 실제 호출은 `--live`, 로컬은 `--local`; 최대 호출·출력·시간 한도는 해당 YAML의 limits다. `--capture-dir reports/<name>`을 지정하면 합성 프롬프트에 대한 원본 요청/응답을 정제해 저장한다. 캡처 모드는 응답을 버퍼링하므로 스트리밍 지연 성능 측정용이 아니다.
