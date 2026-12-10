# Reasoning 구현 계획

Spec: ../specs/2026-12-10-reasoning-design.md

기존의 직접 실행 선호를 유지한다. 구현자가 단일 공통 계약, 보수적인 모델 등록, unknown 거부를 선택했다. 추가 구현 에이전트 없이 직접 작업하고 마지막에 독립 리뷰한다.

- [x] 계약/공급사 매핑 실패 테스트: 공통 ReasoningConfig 입력 검증 및 SDK HTTP 출력, 기본값 보존, off 불가, 잘못된 강도/예산, native 충돌과 DeepSeek 샘플링 회귀.
- [x] models.py의 ReasoningConfig, reasoning.py의 ReasoningCapabilities/get_reasoning_capabilities/map_reasoning, profile/adapters의 native 옵션 병합 구현. 공개 export 및 모델별 등록 문서 작성.
- [x] FastAPI reasoning 지원 조회와 4단계 실행 테스트 먼저 작성. 화면에 공통 설정/강도/예산과 reasoning_tokens 표시, 모델 변경·JSON 편집·조회 경쟁 상태 처리.
- [x] 전체 pytest, Ruff, mypy, Node 문법, 빌드, 브라우저 on/off/강도/모델 변경 확인, 소량 OpenAI on/off 실제 호출 확인.
- [x] 독립 리뷰 중요 수정, README/모델 추가 템플릿 업데이트, 비밀정보 제외 검사, 커밋 및 서버 유지.

Review focus: unknown 모델 자동 추정 방지, 항상-on 모델 off 오류, SDK extra_body 병합 충돌 방지, 예산과 출력 한도, UI 비동기 모델 전환에서 설정 보존.

## 실행 기록

- 공통 입력과 실제 SDK HTTP 변환 실패를 먼저 확인한 후 구현. 신규 reasoning/화면 테스트74개 통과.
- 전체182 passed / 2 skipped(명시 실행하지 않은 live/local). Ruff/mypy23개 파일/Node 문법/빌드/diff 공백 검사 통과.
- OpenAI Responses on(low)/off와 Chat off/on(low SSE) 실측 성공. 각각 reasoning_tokens8/0/0/5. Gemini low 실측 reasoning_tokens137, SDK가 직렬화한 snake_case 중첩 필드를 실제 API가 수용함. 상세는 docs/reasoning.md.
- 브라우저 JSON/모드/강도/예산 양방향 동기화, Kimi off 비활성화, Gemini 수동 off의 사전 오류, 모델 변경 시 reasoning 보존, 모바일390px 가로 넘침 없음 확인.
- 독립 리뷰 중요1건: 구 Claude4.5/4.6 thinking+샘플링 조합. 전송 전 거부 회귀 테스트4개를 먼저 실패시킨 뒤 resolved native thinking으로 검증하도록 수정. 정상top_p와 off 샘플링 보존도 검증.
- Ruling: Grok4.3 문서 간 높은 강도 지원이 충돌하므로 reasoning 가이드의 보수적 부분집합 유지 — 임의로 지원을 확대하지 않음 — 이후 실제 검증에서 확대 가능.
- 예산 입력의 change 이벤트만으로 즉시 동기화되지 않는 브라우저 재현을 확인하고 input 이벤트도 연결, 실제 입력1536이 JSON에 즉시 반영됨을 검증.
- 사용자 화면은 모델 기본값 선택 상태, 서버127.0.0.1:8765 실행 유지.
