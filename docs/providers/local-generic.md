# local-generic 입출력 분석

근거: https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create (2026-12-10).

messages/tools를 사용하고 prompt_tokens→input, completion_tokens→output으로 변환한다. 캐시·추론 상세는 다시 합산하지 않는다. 서버명만으로 모델의 도구·스트림 지원을 추정하지 않으며 기능을 명시 선언한다. usage-only 마지막 이벤트를 보존한다. 테스트 모델 m은 synthetic fixture이며 SDK 2.54.0 경계 재생만 검증한다. 실제 연결은 not_run. 실제 모델·서버·파서 버전은 사용 환경에서 검증해야 한다.
