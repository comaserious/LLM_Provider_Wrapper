# 공통 reasoning 제어

사용자 요구: 에이전트에 적용할 공통 인터페이스와 테스트 화면에서 reasoning on/off 및 지원하는 강도를 지정한다. 기존 Python/FastAPI와 직접 실행 방식을 이어간다.

## 접근과 선택

- provider_options만 노출하면 공급사 지식이 에이전트에 남는다.
- 화면에서만 변환하면 라이브러리 사용자가 같은 동작을 얻지 못한다.
- 선택: GenerateRequest.reasoning에 공통 계약을 추가하고 라이브러리 경계에서 공급사별로 검증·변환한다. 기존 의존성을 사용하고 추가 SDK는 도입하지 않는다.

## 계약

ReasoningConfig(enabled=True, effort=None, budget_tokens=None). 생략/None은 공급사 기본 동작을 보존한다. enabled=False는 실제 off 요청이다. effort는 minimal/low/medium/high/xhigh/max 중 지원되는 정확한 이름만 허용하며 강도 간 동등성이나 토큰 한도를 보장하지 않는다. off와 effort/budget, effort와 budget 동시 지정은 거부한다. budget_tokens는 양의 정수이며 토큰 예산을 지원하는 모델에만 사용한다.

문서로 확인된 모델별 프로필에서 on/off, 지원 강도, 예산 범위를 공개한다. 프로필 미등록 모델/로컬 서버는 reasoning 제어 unknown이며 명시적인 공통 제어를 거부한다. 새로운 모델은 공식 문서 분석과 회귀 테스트 후 프로필에 추가한다. 임의 모델 이름을 기존 모델과 동일하게 추정하지 않는다.

OpenAI: Responses reasoning.effort / Chat reasoning_effort. GPT-5.4 계열 off=none, on 기본 medium. 구 GPT-5 minimal은 off가 아니다. Grok 4.7/4.6은 on만 가능, low/medium/high/xhigh. DeepSeek flash/v4-pro는 thinking.type 및 reasoning_effort(low/high/max). Kimi K3.1 Pro는 always-on, low/high/max(기본 max); K2.5는 thinking toggle. Claude Haiku5.5 등 adaptive 모델은 thinking.type=adaptive/disabled 및 output_config.effort. 구 Claude4.x budget 모델은 enabled+budget_tokens(미지정1024), budget<출력한도. Gemini3.1 FlashLite 등은 thinking_level이며 off 불가; Gemini2.5는 thinking_budget(0=off 지원 모델만, on 기본-1 adaptive). 정확한 등록 범위는 docs/reasoning.md에 기록한다.

공통 제어와 동일한 native 제어를 함께 주면 충돌 오류다. output_config의 effort 이외 필드는 병합해 보존한다. native 옵션만 쓰던 기존 동작은 유지한다. DeepSeek의 샘플링 검증은 변환 후 thinking 상태를 사용한다. on/off/강도는 텍스트/스트림에 동일하게 적용되고 기존 reasoning_tokens 집계는 중복 합산하지 않는다.

## 화면과 API

서버 GET /api/reasoning/{provider}?model=...&transport=...에서 SDK 호출 없이 동일한 지원 정보를 제공한다. 화면에 기본값/on/off, 강도, 지원 시 토큰 예산을 추가한다. 공통 JSON과 양방향 동기화하며 모델 변경은 사용자가 작성한 reasoning 설정을 조용히 삭제하지 않는다. 미지원 설정은 오류로 보여준다. 추론 토큰 상세도 요약에 표시한다.

## 검증

계약 오류/왕복 직렬화, 실제 SDK HTTP 직렬화(OpenAI 양 API 포함), native 충돌, 미지원 off/강도/예산, 기본값 보존, DeepSeek 옵션 검증을 테스트 먼저 작성한다. 화면은 브라우저에서 검증한다. 기존 승인 범위에서 OpenAI 소량 on/off 실측으로 변환과 usage를 확인한다. 문서 규격과 실측 검증을 구분한다.
