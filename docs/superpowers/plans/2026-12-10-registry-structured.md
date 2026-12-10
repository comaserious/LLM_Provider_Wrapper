# Registry + Structured Output 구현 계획

Spec: ../specs/2026-12-10-registry-structured-design.md

- [x] registry 계약 실패 테스트: 기존 defaults/transports/reasoning snapshot, copy 격리, unknown, custom 모델 중복 및 transport 검증.
- [x] registry.json/registry.py 구현, config/factory/catalog/reasoning/옵션 검증의 공통 소비 전환. 기존182개 회귀 통과.
- [x] output_format/structured_output/typed helper 실패 테스트 및 jsonschema 의존성. native HTTP 매핑, 충돌/스키마 사전 검증, JSON 엄격 파싱, 최종 결과/스트림 상태 구현.
- [x] FastAPI profile과 playground JSON 프리셋/방식 선택/검증 표시 테스트 및 UI 구현.
- [x] 기본 wheel 의존성 검증, 전체 테스트/Ruff/mypy/Node/빌드, 소량 실제 호출/브라우저 확인.
- [x] 독립 리뷰/중요 수정, README/프로필 추가 문서, 비밀정보 검사/커밋/실행 서버 유지.

검토 초점: config→registry→models 순환 import, native output_config 병합, JSON-mode와 schema-enforced 차이, 실패 응답 usage 보존, 외부 참조 차단, 일반 호출/스트림 호환 및 패키징.

## 검증 기록 (2026-12-10)

- 통합 후 기존 테스트 유지. 최종 전체223 passed / 2 skipped(명시 활성화하지 않은 live/local).
- wheel/sdist 빌드, SDK 없는 기본 환경의 registry+스키마 검증, Ruff/포맷/mypy25개 파일/Node/diff 검사.
- 실제 Playground: OpenAI Responses JSON·Chat SSE, Claude/Gemini native schema, Kimi 명시 JSON모드 모두 valid. 원본 요청과 normalized status/data/usage 확인. 상세 토큰은 docs/structured-output.md.
- 중첩 Pydantic list[Location] 및 nullable note를 OpenAI Responses에 실제 요청하여 중첩 Python객체 반환 확인(117/26/143토큰, reasoning0).
- 독립 리뷰 Important1: Chat SSE refusal 누락. 먼저 actual-SDK 회귀 실패를 확인하고 delta.refusal 누적+native 상태 보존 후 refused/usage14 통과.
- 리뷰 minor와 자가 검토: custom 전략/transport/default/budget 모순을 등록 단계에서 차단; 검증 프로필 선택도 provider 데이터에서 가져오도록 전환.
- UI 1440px4열/390px1열, 가로 넘침 없음. JSON프리셋/모드와 request 양방향 연동, 미등록 모델의 사전 차단/실제전송없음, 모델 전환 시 스키마 유지 확인. 미확인 모드 안내 문구 보완.
- Provider별 JSONSchema 하위집합은 자동 약화하지 않음. json_object는 명시적 선택이고 API 실행 성공과 스키마 검증 실패를 분리하여 토큰을 보존.
- 기본 의존성에 jsonschema를 추가했으며 SDK 없는 패키징 테스트도 실제 기본 의존성을 격리 준비하도록 갱신.
