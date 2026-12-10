# 구현 및 검증 기록

기준일: 2026-12-10. Python 3.14.10, 브랜치 `codex/provider-wrapper`.

아래는 초기 구현 기록이다. 이후 사용자 제공 키로 수행한 실제 API 검증과 상세 사용량 매핑 수정은 [실측 검증 기록](live-verification-2026-12-10.md)을 참조한다. 최신 오프라인 테스트는 106 passed, 2 skipped다.

공통 입력·출력, 도구 호출 및 상태 보존, 네 가지 transport, 여섯 Provider와 로컬 호환 서버, 토큰 집계, FastAPI 예제, 모델 추가 분석·재생·실제 검증 도구를 구현했다. 멀티모달 실제 처리는 후속 범위이며 콘텐츠 타입 확장 지점을 제공한다.

## 검증 결과

- pytest: 92 passed, 2 skipped. 건너뛴 항목은 명시적 실행이 필요한 클라우드·로컬 서버 통합 테스트다.
- Ruff 및 mypy 통과. wheel·sdist 빌드 및 별도 환경에서 기본 패키지 설치·SDK 없는 import를 확인했다.
- 10개 프로필의 기본 요청·응답을 SDK HTTP 경계에서 재생했다. 입력과 출력의 기대값을 별도로 검증한다.
- 실제 모델/API/로컬 서버 호출은 하지 않았다. `.env`는 읽거나 커밋하지 않았고 배포 파일에서도 제외했다.
- 독립 리뷰를 한 차례 수행하고 주요 지적 9건을 실패하는 회귀 테스트로 재현한 뒤 수정했다. 수정 후 전체 테스트와 타입 검사를 통과했다.

## 독립 리뷰 수정

1. 연결 설정을 변경 불가로 만들고 실제 SDK 연결과 대화 상태의 엔드포인트 식별을 일치시켰다.
2. 표현 불가능한 Chat 블록 순서를 거부하고 도구 실패 여부와 과거 이력의 기능 지원을 검증한다.
3. 완료된 실패 응답의 코드·사용량을 보존하고 명시적 HTTP 429/5xx만 재시도한다.
4. Gemini 도구 결과 입력 토큰을 입력에 포함하고 총량만 보고된 경우도 유지한다.
5. 검증 보고서에서 사용량 미확인과 기능 unknown을 통과/미지원으로 확정하지 않는다. 요청·관찰 모델을 구분한다.
6. Retry-After 부재와 명시적인 0을 구분해 설정 백오프를 보존한다.
7. 모든 transport에서 스트림 블록 인덱스를 최종 공개 콘텐츠와 맞추고 숨겨진 추론 블록을 제외한다.
8. 도구 인자의 NaN·Infinity·지수 오버플로를 실행 가능한 JSON으로 처리하지 않는다.
9. Gemini 차단의 공통 분류와 원본 종료 사유를 함께 보존한다.

## 후속 항목

UsageAccumulator.summary의 모델별 합계 조회는 O(N²)이다. 현재 정확성은 검증했으며 매우 긴 실행에서의 그룹 집계 최적화는 보류했다. 실제 모델의 가용성·서명 유효성은 사용 환경에서 별도 live/local 검증이 필요하다.

## 구현 판단과 영향

아래는 실행 기록의 판단을 발생 순서대로 보존한 것이다. 초기 Git/Python 3.13 환경 판단은 사용자의 Git 추가·Python 3.14 선택으로 대체되었다. 기본 패키지 wheel 테스트는 설치된 잠금 버전의 Pydantic 의존성만 별도 환경에 준비하며, SDK가 없는 조건을 검증한다. 새 레지스트리에서의 의존성 해석은 uv sync와 CI의 범위다.

- Ruling: No Git repository or branch exists; implement in the authorized project directory without initializing or creating an unusable worktree. Adapt Git-dependent task scripts to this ledger and retained test logs. No commits claimed; progress remains on disk. Cost if wrong: no Git rollback/history until the user initializes a repository.
- Ruling: Python 3.13.12 is already available in miniforge; use a project .venv and project-local uv rather than install another system Python. Cost if wrong: minimum-version compatibility must still be checked by CI on 3.11.
- Ruling: User changed target runtime to Python 3.14 and initialized an unborn Git repository. Supersedes earlier no-Git/3.13 rulings. Use project-local managed 3.14 and feature branch codex/provider-wrapper in the same fresh authorized folder; do not relocate the user’s new project. Cost if wrong: no simultaneous-worktree isolation; minimum Python is now 3.14 as requested.
- Task 11: Ruling: Build the wheel before the packaging suite. The default offline installer cannot resolve cached base dependency wheels in this environment, so the isolated wheel test seeds only locked installed Pydantic dependencies and installs the project wheel with --no-deps. Optional SDKs are absent and missing-extra handling is exercised. Cost if wrong: fresh registry dependency resolution is covered by uv sync/CI, not this offline wheel test.
- Final: minor (deferred): UsageAccumulator.summary recomputes per-model aggregates O(N^2); correctness is tested, optimization deferred.
- Final: Ruling: Chat/Responses have no native tool-error boolean; encode errors in a JSON envelope and reject unrepresentable Chat block order. Cost if wrong: prompts expecting raw error text must account for the documented envelope.
- Final: Ruling: Reuse generic profiles for transports without additional provider-specific rules instead of empty subclasses. Cost if wrong: later model-specific differences need a specialized profile before support is declared.
- Final: Ruling: Offline replay cannot establish actual model availability or signature acceptance. Keep actual server/API tests not_run. Cost if wrong: provider/model incompatibilities may remain until explicitly verified.
- Final: Ruling: No base branch or remote exists in the newly initialized repository; preserve the feature branch and local commits without a merge/push flow. Cost if wrong: later integration remains the user's choice; all code is present locally.
