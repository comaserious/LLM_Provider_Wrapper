# 통합 모델 프로필과 구조화된 출력

요구: 제안한 1) 모델 목록·기능·reasoning·옵션 제한 통합, 2) JSON Schema/Pydantic 결과 검증을 구현한다. 기존 Python3.14/FastAPI와 직접 구현·최종 독립 리뷰 방식을 유지한다.

## 접근

현재 Python 상수 중복 유지, Python 전용 레지스트리, 검증 가능한 JSON 레지스트리를 검토했다. 선택은 패키지 내 JSON+Pydantic 검증이다. 모델 추가의 데이터 변경은 한곳에서 하고, 공급사 변환 알고리즘은 어댑터/프로필에 유지한다. 임의 모델의 기능을 이름만으로 추측하지 않는다.

## 통합 레지스트리

registry.json에 Provider 이름·기본 endpoint/transport/model·키 환경변수·허용 native 옵션·샘플링 규칙, 모델 alias/snapshot 형태·지원 transport·기능·reasoning·출력 형식과 근거/검증 수준을 둔다. registry.py가 검증·검색하고 deep copy를 반환한다. 기존 config.DEFAULTS/factory.KEY_ENV와 playground.PROVIDERS는 이 데이터에서 파생해 호환성을 유지한다. 기존 reasoning 모델을 전부 이관하며 기존 옵션 검증은 동일하게 유지한다. 공개 list_providers/list_model_profiles/get_model_profile 및 register_model_profile(중복/덮어쓰기 거부)로 외부 프로젝트의 검증한 로컬 모델도 추가할 수 있다. 등록만으로 실제 검증 완료라고 표시하지 않는다.

## 공통 출력 계약

OutputFormat(type='json_schema'|'json_object', json_schema=dict, name='response'). GenerateRequest.output_format은 선택 필드다. json_schema는 공급사 스키마 경로를 요구하고, json_object는 명시적으로 JSON 모드+로컬 스키마 검증을 선택한다. DeepSeek/Kimi는 확인된 json_object만 우선 등록하며 알려지지 않은 모델은 요청 전 거부한다.

OutputFormat.from_pydantic(Model)는 validation JSON Schema를 생성한다. json_schema 모드에서는 object의 모든 필드를 required로 만들고 additionalProperties=false를 적용하는 명시적인 strict 변환을 한다. 임의 dict/additionalProperties=true, root union/array 등 strict 변환 불가 구조는 오류다. json_object 모드에서는 원래 스키마 의미를 유지한다. 원본 스키마/요청을 변경하지 않는다.

로컬 검증은 jsonschema Draft2020-12를 사용하며 기본 의존성에 추가한다. 스키마 문법 오류와 외부 $ref는 호출 전에 거부한다. 내부 참조는 해석하고 재귀 스키마는 명시적으로 미지원 처리한다. JSON 파싱은 중복 키/NaN/Infinity를 거부한다. 오류에는 값 대신 경로/검증 종류만 남긴다. json_schema native strict 객체 계약은 required/additionalProperties를 사전에 검증한다. JSON 모드에는 스키마와 JSON 출력 지시를 native 시스템 지시에 추가하되 공통 요청은 유지한다.

GenerateResponse.structured_output은 status(valid/invalid/refused/incomplete/tool_call), data, errors를 제공한다. valid일 때만 data를 공개하며 기존 text/usage/attempts는 유지한다. 검증 실패로 자동 재요청하지 않는다. generate_parsed(request, Model)는 OutputFormat.from_pydantic을 적용하고 ParsedResponse[T](response,parsed)를 반환한다. Pydantic 고유 validator까지 검증하며 실패 시 parsed=None, 공통 상태 invalid다. 스트림은 완료 이벤트에서 동일한 검증을 하고 중간 JSON을 유효 데이터로 표시하지 않는다.

## 매핑과 충돌

OpenAI Responses/Grok: text.format. OpenAI Chat: response_format. Anthropic: output_config.format(기존 reasoning effort와 병합). Gemini: response_mime_type 및 response_json_schema. json_object는 OpenAI 호환 response_format 또는 Gemini JSON MIME. native text/response_format/output_config.format/response schema와 공통 출력 설정을 같이 지정하면 오류이며 reasoning 등 다른 native 필드는 보존한다. 미지원 조합은 로컬에서 오류, 서버별 세부 JSON Schema 하위집합은 원본 API 오류도 유지한다.

## 화면과 문서

기존 reasoning 조회 호환 API를 유지하고 /api/profile/{provider}로 같은 프로필 메타데이터를 제공한다. JSON 구조화 프리셋, 지원 출력 방식 선택, common request 내 스키마 편집과 최종 검증 상태/데이터 표시를 제공한다. 미확인 모델의 기능을 UI에서 supported로 덮어쓰지 않는다. 서버 키·주소 설정 원칙과 마스킹은 유지한다.

## 검증

RED→GREEN: 레지스트리 중복/복사/기존 기본값·reasoning 호환, 실제 SDK HTTP 직렬화(OpenAI 양API/Claude/Gemini/Grok 및 JSON 모드), local schema/Pydantic 검증·거절·잘림·tool-call·스트림·사용량 보존, native 충돌과 미지원 사전 차단, 패키징에서 SDK 없이 registry/validation 사용. 전체 테스트·Ruff/mypy/빌드, UI 브라우저, 승인된 범위 내 소량 OpenAI/Claude/Gemini 실측, 독립 최종 리뷰 후 커밋한다.
