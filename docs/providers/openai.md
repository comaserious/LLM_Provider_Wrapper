# openai 입출력 분석

근거: https://developers.openai.com/api/docs/guides/migrate-to-responses (2026-12-10).

Responses transport의 instructions/input/function tools를 사용한다. message/output_text와 function_call을 공통 콘텐츠로 변환하고 reasoning items는 서명·암호화 필드와 함께 후속 입력에 원본대로 보존한다. store=False로 명시하며 OpenAI에서는 encrypted reasoning 반환을 요청한다. input/output 기본량에 cache/reasoning 상세를 중복 합산하지 않는다. stop은 Responses 공통 옵션에서 미지원이다. 정확한 모델 기능은 명시 선언하며 이 프로필의 m은 synthetic fixture ID다. 실제 모델 검증은 not_run. SDK 2.54.0 경계 재생으로 검증한다.

## Live verification (2026-12-10)

Model: `gpt-5.4-mini -> gpt-5.4-mini-2026-03-17`. Text, text streaming, tool roundtrip, streamed tool roundtrip, multi-turn continuation, and usage checks passed. Captured text fixture: `tests/fixtures/providers/live-openai/text.json`. [Verification report](../live-verification-2026-12-10.md). Only this model/configuration is verified; other models require onboarding checks.
