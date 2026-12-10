# 지원 및 검증 현황

검증일: 2026-12-10. Python 3.14.10. 모든 원본 fixture는 synthetic이며 실제 API/로컬 서버 호출은 수행하지 않았다. `m`은 합성 모델 ID이고 live 실행 전 환경변수 또는 프로필에서 실제 모델을 지정해야 한다.

| 프로필 | transport | 공식 규격 분석 | SDK 경계 재생 | 대화 상태/도구 변환 | 실제 모델/서버 |
|---|---|---|---|---|---|
| openai | Responses | [분석](providers/openai.md) | passed (synthetic) | passed (합성 도구 상태 + SDK 왕복) | not_run |
| grok | Responses | [분석](providers/grok.md) | passed (synthetic) | 공용 어댑터 재생; 실제 모델 추가 검증 필요 | not_run |
| anthropic | Messages | [분석](providers/anthropic.md) | passed (synthetic) | passed (합성 도구 상태 + SDK 왕복) | not_run |
| gemini | Gemini native | [분석](providers/gemini.md) | passed (synthetic) | passed (합성 도구 상태 + SDK 왕복) | not_run |
| deepseek | Chat | [분석](providers/deepseek.md) | passed (synthetic) | passed (합성 도구 상태 + SDK 왕복) | not_run |
| kimi | Chat | [분석](providers/kimi.md) | passed (synthetic) | passed (합성 도구 상태 + SDK 왕복) | not_run |
| local-generic | Chat | [분석](providers/local-generic.md) | passed (synthetic) | 공용 어댑터 재생; 실제 모델 추가 검증 필요 | not_run |
| ollama | Chat | [분석](providers/ollama.md) | passed (synthetic) | 공용 어댑터 재생; 실제 모델 추가 검증 필요 | not_run |
| vllm | Chat | [분석](providers/vllm.md) | passed (synthetic) | 공용 어댑터 재생; 실제 모델 추가 검증 필요 | not_run |
| lmstudio | Chat | [분석](providers/lmstudio.md) | passed (synthetic) | 공용 어댑터 재생; 실제 모델 추가 검증 필요 | not_run |

기능의 supported 선언과 검증의 passed는 별개다. 프로필의 도구 선언은 합성 테스트 설정이며, 임의의 실제 모델에 대한 지원 보장이 아니다. 모델/API/SDK/서버 또는 도구 파서가 변경되면 분석과 관련 테스트를 다시 실행한다.

기본 개발 도구: `.venv/bin/python -m tools.provider_probe --profile tests/profiles/openai.yaml` (replay). 실제 호출은 `--live`, 로컬은 `--local`; 최대 호출·출력·시간 한도는 해당 YAML의 limits다. `--capture-dir reports/<name>`을 지정하면 합성 프롬프트에 대한 원본 요청/응답을 정제해 저장한다. 캡처 모드는 응답을 버퍼링하므로 스트리밍 지연 성능 측정용이 아니다.
