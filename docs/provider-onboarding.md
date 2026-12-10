# Provider·모델 추가 가이드

1. `docs/providers/_template.md`를 복사하고 공식 요청·응답·스트림·도구·사용량 규격과 확인일을 기록한다.
2. 기존 transport와 프로필을 재사용할 수 있는지 확인한다. 같은 공급사의 새 모델도 옵션과 기능 차이를 분석한다.
3. `tests/profiles/<id>.yaml`에 모델/서버 조합, 자격증명 환경변수 **이름**, 기능 선언, 호출·출력·시간 한도를 기록한다.
4. 합성 또는 정제한 원본을 `tests/fixtures/providers/<id>/`에 저장한다. metadata.origin은 synthetic/captured로 구분한다.
5. `tests/expected/<id>/`에는 공급사 요청과 공통 응답의 기대값을 **독립적으로** 작성한다. 변환기의 출력을 자동 승인하지 않는다.
6. 공통 계약·입력 변환·출력 정규화·스트림·도구 왕복·사용량 테스트를 실행한다.
7. 명시적으로 실제 호출을 실행한 경우에만 실검증 날짜와 모델/SDK/서버 버전을 갱신한다. 그렇지 않으면 not_run 사유를 남긴다.

기본 검증: `.venv/bin/python -m pytest -m 'contract or replay' -q`.
기본 테스트는 실제 네트워크를 차단한다. `.env`를 자동으로 읽지 않으며 키가 존재해도 유료 API를 자동 호출하지 않는다.

텍스트와 도구는 첫 버전의 콘텐츠 타입이다. 이미지·오디오·파일 확장 시 입력과 출력 기능을 따로 선언하고 각각의 요청·응답·사용량 시나리오를 추가한다. 지원하지 않는 입력을 조용히 삭제하지 않는다.

결과 판정에서 unknown은 not_run(검증 보류)이며 unsupported와 구분한다. 보고되지 않은 기본 사용량을 usage 시나리오 통과로 처리하지 않는다. requested_model과 observed_models를 구분해 alias가 가리킨 실제 모델을 기록한다.

## 통합 레지스트리 사용

모델 메타데이터 원본은 `src/llm_provider_wrapper/registry.json`입니다. 새 모델의 기능·reasoning·출력 형식·옵션 제한은 [통합 모델 프로필](model-registry.md)에 따라 등록합니다. 외부 프로젝트에서는 검증한 로컬 모델을 `register_model_profile`로 추가할 수 있습니다. 기존 공급사 변환을 재사용해도 새로운 alias/서버 조합의 검증은 따로 필요합니다.
