# Provider Lab Implementation Plan

**Goal:** 로컬에서 모델/API를 선택하고 공통·실제 입출력을 비교하는 테스트 화면을 제공한다.
**Spec:** ../specs/2026-12-10-playground-design.md
**Architecture:** 기존 어댑터와 HTTPX 관찰 경계를 사용하며 FastAPI에서 정적 프론트와 JSON 검증 API를 제공한다.
**Tech Stack:** Python 3.14, 기존 SDK/FastAPI/HTTPX, python-dotenv, HTML/CSS/JavaScript.

## Task 1: OpenAI 두 API 계약

- [x] Chat 전용 요청에서 max_completion_tokens와 reasoning_effort를 사용하는 실패 테스트 작성.
- [x] 두 API 모두 OpenAI 모델 옵션 검증을 적용하고 factory/profile/어댑터 수정.
- [x] 기존 공급사들의 max_tokens 동작과 전체 오프라인 테스트 확인.

## Task 2: 모델 목록과 4단계 추적 API

- [x] examples/playground의 catalog/trace/app에 대한 FastAPI+MockTransport 실패 테스트 작성.
- [x] 실제 요청/응답 관찰, 마스킹, JSON/SSE 변환, 오류 및 사전 검증 실패 구현.
- [x] 서버 설정 기반 모델 조회와 캐시, 프로토콜 허용 목록, 로컬 주소/기본 바인딩 검증.

## Task 3: 테스트 화면과 실행 명령

- [x] 4개 JSON 패널, Provider/검색 가능한 모델/API 선택, 프리셋, 스트림 검사, 복사 구현.
- [x] tools.playground CLI에서 명시적 로컬 .env 로드 후 서버 실행. 라이브러리 자동 로드 동작은 유지.
- [x] 브라우저에서 좁은 화면과 넓은 화면, 모델/API 전환, 오류와 생성 결과 확인.

## Task 4: 검증과 기록

- [x] OpenAI Chat/Responses 실제 소량 호출로 4단계 비교 확인.
- [x] 전체 테스트, Ruff, mypy, 빌드, 배포 파일의 자격증명 제외 확인.
- [x] 독립 리뷰 후 중요 수정은 실패하는 테스트로 검증. README에 실행법 기록하고 커밋.

## 검증 결과 (2026-12-10)

- Python 3.14.10, 전체 오프라인 테스트 119 passed / 2 skipped (명시적으로 실행하지 않은 live/local).
- Ruff, Python 포맷, mypy(라이브러리 22개 파일), Node JavaScript 문법, wheel/sdist 빌드 통과.
- 브라우저 실제 호출: gpt-5.4-mini Responses JSON (11/5/16 토큰), Chat SSE (11/4/15), Responses SSE (10/5/15). 세 경우 모두 원본 전송 경로·응답과 공통 결과를 확인.
- Responses SSE의 공통 이벤트/최종 응답 전환과 전송 전 검증 오류 표시 확인.
- 1440px 4열, 390px 1열 화면과 가로 넘침 없음 확인. 기본 뷰포트로 복구하고 화면은 실행 준비 상태로 남김.
- 독립 리뷰에서 Critical/Important 없음. 공통 이벤트 표시 제안을 반영.
- 잘못된 로컬 URL 인증정보와 예상하지 못한 모델 목록 형식은 회귀 테스트로 검증 후 보완.
- 버전 관리 대상 파일과 배포 아카이브에서 알려진 실제 API 키가 없음을 검사. .env/.cache/.venv/reports는 배포물에서 제외.
