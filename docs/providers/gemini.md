# Gemini 입출력 분석

공식 근거: https://aistudio.google.com/docs/function-calling 및 설치한 google-genai 1.75.0 타입/변환기 (2026-12-10).

generate_content API의 system_instruction/contents/parts와 함수 선언을 사용한다. SDK 자동 함수 실행은 disable=True다. model 역할과 thought_signature가 포함된 원본 parts를 후속 요청에 보존한다. 함수 ID가 없으면 공통 ID와 원본 함수명 대응을 기록한다. prompt_token_count는 입력, total_token_count에서 입력을 뺀 값은 추론을 포함한 출력이며 thoughts_token_count는 상세로만 보존한다. 기본 입력과 total이 없으면 임의 추론 합계를 만들지 않는다. SDK 1.75.0 synthetic HTTP/SSE fixture 검증이며 실제 모델/API 검증은 not_run. 모델 m은 합성 식별자다.
