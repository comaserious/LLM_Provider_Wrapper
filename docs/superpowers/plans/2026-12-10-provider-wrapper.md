# Python LLM Provider Wrapper Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Python/FastAPI 에이전트가 같은 입력·출력 인터페이스로 여섯 클라우드 Provider와 로컬 OpenAI 호환 서버를 사용하고, 모델별 응답 분석·회귀 테스트·토큰 집계를 재사용하도록 한다.

**Architecture:** 공급사와 독립적인 타입·클라이언트·사용량 집계를 중심에 두고 네 가지 transport 어댑터를 연결한다. Provider/모델/서버별 프로필은 기능·옵션·사용량 차이를 정의한다. 입력 변환과 출력 정규화는 각각 검증하고, 실제 호출은 기본 오프라인 테스트와 분리한다.

**Tech Stack:** Python 3.14+, Pydantic 2, asyncio, 공식 OpenAI/Anthropic/Google Gen AI Python SDK, httpx 기반 테스트 transport, pytest/pytest-asyncio, PyYAML, FastAPI 예제, uv, Ruff, mypy.

**Spec:** [승인된 설계안](../specs/2026-12-10-provider-wrapper-design.md). Provider 분석은 [템플릿](../../providers/_template.md)을 사용한다. 아래 경로는 저장소 루트 기준이다.

## Global Constraints

- Python 3.14 이상, 비동기 우선, Pydantic 2 기반 데이터 계약을 사용한다.
- 기본 패키지에 전체 SDK를 강제 설치하지 않고 `openai`, `anthropic`, `gemini`, `all` 선택 의존성을 제공한다.
- 일차 범위는 텍스트, 일반 함수 도구 호출, 스트리밍, 사용량, 오류, FastAPI 연동이다.
- 도구의 실제 실행, 에이전트 반복 루프, 메모리, DB 저장은 사용하는 프로젝트의 책임이다.
- 공통화는 양방향이다. `generate()`와 `stream()`은 같은 입력 계약을 사용한다.
- 미제공 값은 `None`이다. `0`으로 대체하지 않는다.
- 캐시 읽기·쓰기·추론 값은 상세 항목이다. `input + output + cache + reasoning`처럼 합산하지 않는다.
- 기본 `max_attempts=1`. SDK 내부 재시도는 끄고 Wrapper에서 시도를 기록한다.
- 지원하지 않는 옵션을 조용히 삭제하거나 다른 기능으로 바꾸지 않는다.
- 로컬 연결 실패를 외부 클라우드 호출로 대체하지 않는다.
- 실제 멀티모달, 구조화 출력, 공통 reasoning 제어, 비용/예산 엔진과 자동 Provider 전환은 후속 범위다.
- 공식 규격 분석과 매핑 기록을 각 어댑터/모델 구현보다 먼저 수행한다. 실제 호출을 못 한 대상은 미검증 상태를 유지한다.

## Review Focus

- 같은 모델 ID를 사용하는 서로 다른 서버의 대화 상태 교차 전송: Task 2의 `test_rejects_foreign_endpoint_state`가 전송 전 거부를 검증한다.
- 교차 도구 인자 조각·빈 스트림 조각·사용량 전용 마지막 이벤트: Task 4의 `test_interleaved_tools_and_usage_only_tail`이 올바른 조립과 최종 사용량을 검증한다.
- 0/누락 토큰, 캐시 입력의 포함/별도 보고, 출력에 포함된 추론: Task 1·7의 사용량 테스트가 합산 의미를 고정한다.
- 공유 클라이언트의 동시 실행·기록 콜백 실패·사용자 취소: Task 2·10이 실행 분리, 응답 유지, 즉시 자원 정리를 검증한다.
- 키가 존재하는 CI에서의 우발적 실제 호출·알 수 없는 기능·재생 결과의 실검증 오표기: Task 3·9·11이 네트워크 차단, 미지원/미검증 구분과 보고서 정확성을 검증한다.

## 작업 환경과 실행 원칙

- 계획 작성 시 `python3 --version`은 3.9.6이고 `uv`는 PATH에 없다. 구현 시작 시 다른 Python 3.14+와 uv가 있는지 먼저 확인하고, 없으면 환경에 허용된 설치 방법으로 준비한다. 3.9에서 이 패키지를 실행하지 않는다.
- 아래 uv/pytest 명령은 구현할 환경의 검증 명령이며 현재 실행 가능한 제품이 있다는 뜻은 아니다.
- 실행 시점에 Git 저장소/관리 worktree를 다시 확인한다. 현재는 Git 저장소가 아니므로 문서 작업을 위해 임의로 초기화하지 않았다. 각 작업의 commit 단계는 기존 또는 실행 과정에서 마련한 Git 환경에서만 수행하며 그렇지 않으면 작업 결과를 보존하고 커밋 미수행으로 기록한다.
- 각 작업은 실패하는 동작 테스트 → 의도한 실패 확인 → 구현 → 통과 확인 순서로 수행한다. 핵심 테스트를 통과한 다음 새로운 근거 없이 반복 실행하지 않는다.
- 기본 테스트는 실제 네트워크를 차단한다. live 호출, 로컬 모델 다운로드, 서버 설치를 기본 검증에 끼워 넣지 않는다.

## 파일 구조와 책임

```text
pyproject.toml / uv.lock               패키지·선택 의존성·개발 환경
src/llm_provider_wrapper/
  __init__.py / py.typed               공개 export, 타입 패키지
  models.py                           요청·메시지·응답·연속성 상태
  config.py / capabilities.py          연결 설정, 기능/옵션 검증
  errors.py                           공통 예외와 오류 메타데이터
  usage.py                            사용량 타입, 시도 기록, 실행 집계
  stream.py                           공통 이벤트, 스트림 수명, 조각 조립
  client.py / factory.py               호출·재시도·콜백, lazy SDK 생성
  adapters/base.py                     어댑터 Protocol
  adapters/openai_chat.py              호환 Chat 입력·응답·이벤트 변환
  adapters/openai_responses.py         Responses 입력·항목·이벤트 변환
  adapters/anthropic_messages.py       네이티브 Messages 변환
  adapters/gemini_native.py            네이티브 Gemini 변환
  profiles/base.py                     모델/서버 차이 프로필 계약
  profiles/local.py                    generic/Ollama/vLLM/LM Studio 설정
  profiles/deepseek.py / kimi.py       호환 공급사의 차이
  profiles/openai.py / grok.py         Responses 공급사의 차이
  profiles/anthropic.py / gemini.py     네이티브 모델별 기능·옵션·사용량
tests/
  conftest.py                         marker/실제 호출 opt-in/네트워크 차단
  helpers/fake_adapter.py             외부 키 없는 결정적 어댑터
  helpers/profiles.py / replay.py       테스트 프로필·SDK 경계 원본 재생
  helpers/probe.py / reporting.py       호출 제한·수집·검증 보고서
  scenarios/                          공통 입력·시나리오·검증 조건
  profiles/*.yaml                     비밀값 없는 모델/서버 테스트 설정
  fixtures/providers/<profile>/        정제한 원본·순서 있는 이벤트·출처
  expected/<profile>/                 독립적으로 검토한 요청/공통 결과
  contracts/ / replay/ / integration/ / fastapi/ / packaging/
tools/provider_probe.py               개발용 분석·원본/공통 결과 비교 CLI
examples/fastapi_app/                 lifespan·DI·JSON·SSE 예제
examples/tool_roundtrip.py            부작용 없는 가짜 도구 왕복 예제
docs/providers/*.md                   Provider/모델별 입출력 분석
docs/provider-onboarding.md           새 모델 분석·테스트·등록 절차
docs/support-matrix.md                문서/재생/실제 검증 상태
.env.example / .gitignore / .github/workflows/tests.yml
```

## 작업 간 공통 타입 결정

아래는 설계를 구체화한 구현 기본값이다. 이후 작업은 이름과 의미를 그대로 사용한다.

- `TextBlock(type="text", text: str)`.
- `ToolCallBlock(type="tool_call", id: str, name: str, arguments_json: str, arguments: dict[str, JsonValue] | None, parse_error: str | None, complete: bool)`; 불완전/잘못된 인자는 실행하지 않는다.
- `ToolResultBlock(type="tool_result", tool_call_id: str, content: str, is_error: bool=False)`.
- `ContentBlock`은 위 세 타입의 discriminated union이다. 멀티모달 블록은 이번에 구현하지 않고 이후 union 확장 지점으로 둔다.
- `Message(role: Literal["user", "assistant", "tool"], content: list[ContentBlock], provider_state: ContinuationState | None=None)`; 시스템 지시는 `GenerateRequest.system`에 둔다. 역할별 허용 블록과 도구 결과 참조를 검증한다.
- `ToolDefinition(name: str, description: str | None, parameters: dict[str, JsonValue])`와 `ToolChoice(mode: Literal["auto", "none", "required", "named"], name: str | None=None)`.
- `GenerateRequest(messages: list[Message], system: str | None=None, tools: list[ToolDefinition]=[], tool_choice: ToolChoice | None=None, max_output_tokens: int | None=None, temperature: float | None=None, top_p: float | None=None, stop: list[str] | None=None, provider_options: dict[str, JsonValue]={}, run_id: str | None=None)`; 가변 기본값은 Pydantic default_factory로 격리한다.
- `ContinuationState(schema_version=1, provider: str, transport: str, model: str, endpoint_id: str, message_digest: str, payload: dict[str, JsonValue])`. 메시지의 native 재생 데이터를 보존한다. 정규화 메시지와 native 재생을 중복 전송하지 않는다. binding 또는 메시지 digest가 맞지 않으면 거부한다.
- `GenerateResponse(provider: str, model: str, request_id: str | None, message: Message, finish_reason: FinishReason, provider_finish_reason: str | None, usage: TokenUsage, attempts: tuple[AttemptRecord, ...]=(), diagnostics: tuple[str, ...]=())`. `text`, `tool_calls`, `continuation`은 message에서 읽는 computed property이며 중복 저장하지 않는다.
- `TokenUsage` 필드는 설계 8절을 그대로 사용한다. 첫 버전은 추정치를 생성하지 않는다. `complete`는 기본 입력/출력/총량이 확인된 상태이며 캐시/추론 상세 부재만으로 내려가지 않는다.
- `AttemptRecord(attempt_id, call_id, run_id, provider, model, status, usage, recording_status)`; status는 `succeeded/failed/cancelled`, recording_status는 `not_requested/recorded/failed`. 내부 계측과 저장 콜백 결과는 별도이며 콜백 실패가 사용량 수치를 바꾸지 않는다.
- `UsageAccumulator.record(attempt: AttemptRecord) -> None`, `summary(*, run_id: str | None=None) -> UsageSummary`. `UsageSummary(totals: TokenUsage, observed_counts: dict[str, int], attempt_count: int, unknown_usage_attempt_count: int, completeness, by_provider_model: dict[str, dict[str, TokenUsage]])`는 각 필드의 확인 건수와 공급사/모델 소계를 제공한다. 모든 값이 미확인이면 합계를 0이라고 표시하지 않는다.
- 이벤트 union: `ResponseStarted`, `TextDelta(block_index, text)`, `ToolCallDelta(block_index, id?, name?, arguments_delta)`, `UsageUpdated(usage)`, `ResponseCompleted(response)`; 각 타입은 고정 `type` discriminator를 가진다. `UsageUpdated`는 누적 공통 스냅샷이고 합산용 증분이 아니다.
- `LLMError`와 하위 예외는 안전한 원본 오류 코드, 상태 코드, 요청 ID와 확인된 attempts를 가진다. 전체 HTTP 본문/자격증명을 예외 문자열에 자동 포함하지 않는다.
- `LLMStream`은 async iterator/context manager이며 `aclose()`와 읽기 전용 `attempts`를 제공한다. 중단된 스트림의 계측은 이 속성과 콜백으로 확인한다. 정상 종료에서만 `ResponseCompleted`를 발생시킨다.
- `ProviderAdapter`는 `generate(request)`, `stream(request)`, `aclose()`를 제공한다. `LLMClient(adapter, *, retry: RetryPolicy | None=None, on_attempt: Callable[[AttemptRecord], Awaitable[None]] | None=None)`가 실행 계측을 담당한다.
- `create_client(config: ProviderConfig, *, on_attempt: Callable[[AttemptRecord], Awaitable[None]] | None=None) -> LLMClient`; 직접 SDK client를 외부에 노출하지 않는다.
- `ProviderConfig`의 추가 기본값은 `retry=RetryPolicy(max_attempts=1)`, `default_max_output_tokens=None`, `usage_callback_timeout_seconds=5.0`이다. 요청의 출력 제한이 없으면 명시된 클라이언트 기본값을 쓰고, 둘 다 없으면서 공급사가 필수로 요구하면 전송 전 InvalidRequestError로 거부한다.
- 공통 오류 이름은 `AuthenticationError`, `RateLimitError`, `LLMTimeoutError`, `LLMConnectionError`, `InvalidRequestError`, `UnsupportedFeatureError`, `ProviderServerError`, `ProtocolError`, `MissingDependencyError`로 고정한다. 취소에는 asyncio.CancelledError를 그대로 사용한다.

## Task 1: 공통 입출력·사용량 계약과 실행 가능한 개발 환경

**Files:** Create `pyproject.toml`, `src/llm_provider_wrapper/{__init__,models,config,capabilities,errors,usage}.py`, `src/llm_provider_wrapper/py.typed`, `tests/contracts/test_models.py`, `tests/contracts/test_usage_types.py`, `.gitignore`.

**Interfaces:** 위 공통 타입 중 요청/응답/상태/설정/사용량/오류 타입을 제공한다. `Capabilities`는 기능별 supported/unsupported/unknown 상태와 옵션 제약을 가진다. `RetryPolicy(max_attempts=1)`를 config.py에 정의한다. `ProviderConfig`는 SDK용 SecretStr 자격증명, 검증된 URL, 선택 의존성 이름, 명시적 모델 ID를 받으며 로컬은 base_url 필수다.

- [ ] **Step 1:** Python 3.14+와 uv를 준비하고 pyproject에 src layout, 기본 Pydantic 의존성, 선택 SDK extras와 dev 그룹을 선언한다. SDK의 정확한 버전은 공식 문서를 확인한 뒤 uv.lock에 고정한다. dev에는 pytest, pytest-asyncio, pytest-socket, httpx, PyYAML, Ruff, mypy, build를 포함한다. FastAPI는 별도 `fastapi` extra다.
- [ ] **Step 2:** 모델 의미를 고정하는 실패 테스트를 작성한다. `test_missing_usage_is_not_zero`: `TokenUsage()`의 기본 수치는 None/source unavailable. `test_zero_usage_is_preserved`: 보고값 0은 0. `test_message_roundtrip_preserves_blocks`: text/tool/result와 상태의 `model_dump_json()` → `model_validate_json()` 왕복 보존. `test_unknown_input_is_rejected`: 알 수 없는 블록/옵션 필드와 잘못된 역할 조합은 ValidationError. `test_request_defaults_are_isolated`: 한 요청의 tools 변경이 다른 요청에 영향 없음.
- [ ] **Step 3:** `uv sync --python 3.14 --group dev` 후 `uv run pytest tests/contracts/test_models.py tests/contracts/test_usage_types.py -q`를 실행한다. import/미구현으로 의도한 실패를 확인한다.
- [ ] **Step 4:** 타입을 구현한다. 확장 옵션을 제외한 요청 extra 필드는 거부하고, text/tool_calls는 순서 있는 원본 블록에서 계산한다. 오류 객체와 생성 응답에 임의의 SDK 타입을 포함하지 않는다. 단순 타입 검증을 공급사별 스키마 지원 보장으로 표현하지 않는다.
- [ ] **Step 5:** Step 3 테스트, `uv run ruff check src tests`, `uv run mypy src/llm_provider_wrapper`가 통과하는지 확인한다. Git 사용 가능 시 이 작업 파일만 커밋한다: `feat: define common request response and usage contracts`.

핵심 테스트의 수치 계약:

```python
def test_missing_usage_is_not_zero():
    usage = TokenUsage()
    assert usage.input_tokens is None
    assert usage.total_tokens is None
    assert usage.source == "unavailable"

def test_zero_usage_is_preserved():
    usage = TokenUsage(input_tokens=0, output_tokens=0, total_tokens=0,
                       source="reported", completeness="complete")
    assert usage.total_tokens == 0
    assert usage.completeness == "complete"
```

## Task 2: 가짜 Provider로 클라이언트·스트리밍·시도 집계 검증

**Files:** Create `src/llm_provider_wrapper/{client,stream}.py`, `src/llm_provider_wrapper/adapters/base.py`, `tests/helpers/fake_adapter.py`, `tests/contracts/{test_client,test_stream,test_usage_ledger,test_continuation}.py`. Modify `usage.py`, `capabilities.py`, `errors.py`, 공개 exports.

**Interfaces:** 공통 결정의 `LLMClient`, `LLMStream`, 이벤트, `UsageAccumulator`를 제공한다. `validate_request(request: GenerateRequest, config: ProviderConfig, capabilities: Capabilities) -> None`, `endpoint_id(base_url: str) -> str`를 capabilities.py/config.py에 둔다. FakeAdapter는 순서 있는 응답/예외/이벤트를 주입받고 실제 호출 횟수와 close 횟수를 노출한다.

- [ ] **Step 1:** `test_generate_returns_common_response`와 `test_same_request_for_generate_and_stream`을 작성한다. 두 경로가 같은 request를 받고 정상 완료 응답이 같은 공통 값을 가진다고 단언한다.
- [ ] **Step 2:** 실패 테스트를 추가한다. `test_rejects_foreign_endpoint_state`: 동일 provider/model이라도 base_url이 다른 상태는 전송 횟수 0. `test_rejects_modified_message_state`: digest 불일치는 전송 전 거부. `test_unknown_tool_support_requires_override`: 미확인 도구 지원을 명시 선언 없이 호출하지 않음. `test_stream_break_and_cancellation_close_once`: async context 종료 시 상위 close 1회, CancelledError 전파, 완료 이벤트 없음.
- [ ] **Step 3:** 집계 테스트를 작성한다. 같은 attempt 두 번 기록해도 시도 수 1; 입력 10/출력 5의 성공 뒤 사용량 미확인 실패를 기록하면 확인된 총량 15·시도 2·미확인 1·partial. `test_usage_callback_failure_preserves_response`: 응답 유지 및 diagnostics에 고정 코드 `usage_recording_failed`, 민감한 예외 문자열 제외. 두 run_id를 동시 호출해 소계가 섞이지 않음.
- [ ] **Step 4:** `uv run pytest tests/contracts -q`에서 의도한 실패를 확인하고 client/stream/ledger를 구현한다. 자동 재시도는 opt-in 429/명확한 5xx에만 적용하고 Retry-After/백오프와 최대 시도를 지킨다. 부분 이벤트 이후, 결과 불명확한 연결 종료, 취소는 재시도하지 않는다. 콜백은 동기적으로 await하며 타임아웃은 설정값으로 제한하고 자원 종료를 방해하지 않는다.
- [ ] **Step 5:** `test_retry_records_each_attempt`, `test_partial_stream_is_never_retried`, `test_timeout_is_not_retried`, `test_callback_timeout_does_not_leak_stream`을 실행한다. 성공/실패/취소 모두 계측하고 마지막 확실한 사용량만 보존한다. `uv run pytest tests/contracts -q`와 lint/type 검사를 통과 후 커밋한다: `feat: add async client streaming lifecycle and usage accounting`.

## Task 3: 새 모델 분석·테스트 프로필·오프라인 재생 기반

**Files:** Create `tests/conftest.py`, `tests/helpers/{profiles,replay}.py`, `tests/scenarios/{text,conversation,tools,stream,usage}.json`, `tests/profiles/fake.yaml`, `tests/fixtures/providers/fake/`, `tests/expected/fake/`, `tests/contracts/test_harness.py`, `tests/replay/test_fake_profile.py`, `docs/provider-onboarding.md`. Modify `pyproject.toml`, `docs/providers/_template.md` 필요 시.

**Interfaces:** `TestProfile`은 id/provider/model/transport/server_profile/base_url 또는 base_url_env/api_key_env/capabilities/scenarios/versions/limits를 가진다. limits는 max_attempts·max_output_tokens·timeout_seconds 필수다. limits.max_attempts는 모든 시나리오를 합친 전송 시도 한도이며 Wrapper 재시도 횟수와 별개다. `load_profile(path: Path) -> TestProfile`, `load_case(profile_id: str, scenario: str) -> ReplayCase`를 제공한다. ReplayCase는 common_request, native_request_expected, native_responses, common_response_expected, metadata(origin, versions, verified_at)를 가진다. `async run_replay(profile_id: str, scenario: str) -> ReplayResult`는 원본 재생 후 `request_matches: bool`, `response: GenerateResponse`, `events: list[StreamEvent]`를 반환한다. 각 공급사 분석/fixture 추가 작업은 이 함수를 재사용한다.

- [ ] **Step 1:** `test_profile_requires_limits_and_no_secrets`, `test_fixture_origin_is_explicit`, `test_common_input_is_checked_independently`를 작성한다. 공통 입력 변환 결과가 잘못되면 응답 정규화가 맞아도 실패해야 한다.
- [ ] **Step 2:** 키가 환경변수에 있어도 일반 테스트에서 네트워크 호출이 차단되고 live 테스트는 `not_run`으로 기록되는 `test_offline_default_blocks_network`를 작성한다. socket 차단이 httpx MockTransport와 로컬 ASGI transport는 막지 않도록 한다.
- [ ] **Step 3:** `uv run pytest tests/contracts/test_harness.py tests/replay/test_fake_profile.py -q`의 의도한 실패를 확인하고 프로필 로더/재생 도구를 구현한다. fixture는 SDK HTTP 경계의 원본 응답 또는 명시된 SDK 이벤트를 재생하며 SDK 자체 파서와 정규화기를 모두 통과시킨다.
- [ ] **Step 4:** pytest marker `contract`, `replay`, `live`, `local` 및 옵션 `--run-live`, `--run-local`, `--profile`을 등록한다. 기본 실행에서 live/local은 건너뛰고 네트워크를 차단한다. 활성화한 live/local에서 필요한 키/서버가 없으면 configuration error를 내고 보고서에는 not_run 사유를 남긴다. localhost HTTP도 --run-local 없이 허용하지 않는다.
- [ ] **Step 5:** 새 모델 절차, 키 없는 실행 명령, synthetic/captured 구분, 원본과 독립 기대값 작성, 멀티모달 추가 시 양방향 시나리오 확장 방법을 onboarding 문서에 적는다. 위 테스트와 `uv run pytest -m 'contract or replay' -q` 통과 후 커밋한다: `test: add provider profiles and offline request response replay`.

## Task 4: OpenAI 호환 Chat과 로컬 서버를 끝까지 연결

**Files:** Create `adapters/openai_chat.py`, `profiles/{base,local}.py`, `factory.py` (모두 src 패키지 하위), `docs/providers/{local-generic,ollama,vllm,lmstudio}.md`, `tests/profiles/{local-generic,ollama,vllm,lmstudio}.yaml`, 각 프로필 fixture/expected 디렉터리, `tests/replay/test_openai_chat.py`, `tests/contracts/test_factory.py`.

**Interfaces:** `ProviderProfile` Protocol은 `capabilities_for(config: ProviderConfig) -> Capabilities`, `validate_options(request: GenerateRequest, config: ProviderConfig) -> None`, `map_options(request: GenerateRequest, config: ProviderConfig) -> dict[str, JsonValue]`, `normalize_usage(raw_usage: Mapping[str, JsonValue], *, previous: TokenUsage | None=None) -> TokenUsage`를 제공한다. 프로필 함수는 순수 변환이며 네트워크를 호출하지 않는다. `OpenAIChatAdapter(config: ProviderConfig, profile: ProviderProfile, sdk_client: Any | None=None)`를 제공하고 factory는 선택한 SDK만 lazy import한다. sdk_client는 내부 테스트 주입점이다. native 메시지/블록 재생은 각 transport 어댑터가 맡고 프로필은 해당 공급사의 옵션·usage 의미 차이를 처리한다.

- [ ] **Step 1:** 공식 서버 문서와 사용할 SDK 버전을 확인해 분석 문서·프로필을 먼저 작성한다. 모델 목록 조회가 도구 지원을 보장한다고 가정하지 않는다. 실제 모델 ID는 환경에서 명시하고 서버가 없으면 synthetic fixture만 사용해 live 미검증으로 기록한다.
- [ ] **Step 2:** 공통 시스템/메시지/도구/도구 결과/옵션 생략/출력 제한이 기대 native 요청과 일치하는 실패 테스트를 작성한다. `test_local_url_never_uses_cloud_default`, `test_missing_local_url_fails_before_send`, `test_provider_option_collision_is_rejected`를 포함한다. 충돌 검사는 model/messages/tools/stream 및 SDK 전송 필드까지 포함한다.
- [ ] **Step 3:** `test_text_and_tool_roundtrip`, `test_interleaved_tools_and_usage_only_tail`, `test_invalid_and_truncated_tool_arguments`, `test_empty_content_and_unknown_finish_reason`, `test_cumulative_usage_is_not_summed`을 fixture로 작성한다. 예: 원본 input=20/output=8/reasoning=3이면 공통 total=28; reasoning을 더한 31이 아니다.
- [ ] **Step 4:** `uv sync --group dev --extra openai`와 `uv run pytest tests/replay/test_openai_chat.py tests/contracts/test_factory.py -q`로 실패를 확인하고 구현한다. SDK 재시도는 0이다. usage 포함 스트리밍 옵션은 지원 선언된 경우만 보내고 usage 미제공은 None으로 유지한다. 조각은 block_index 기준으로 조립한다. 알 수 없는 콘텐츠 의미를 조용히 버리지 않고 ProtocolError 또는 명시 미지원 오류로 처리한다.
- [ ] **Step 5:** SDK HTTP 경계 재생, factory lazy import, 로컬 주소, 스트림 자원 해제를 검증한다. `uv run pytest -m 'contract or replay' -q` 통과 후 커밋한다: `feat: support local OpenAI compatible chat endpoints`.

핵심 회귀 fixture의 단언(입력 20, 출력 8, 출력에 포함된 추론 3):

```python
async def test_reasoning_is_not_added_twice():
    result = await run_replay("local-generic", "reasoning_usage")
    assert result.request_matches is True
    assert result.response.usage.total_tokens == 28
    assert result.response.usage.reasoning_tokens == 3
```

## Task 5: DeepSeek·Kimi 프로필과 모델 추가 첫 적용

**Files:** Create `src/llm_provider_wrapper/profiles/{deepseek,kimi}.py`, `docs/providers/{deepseek,kimi}.md`, `tests/profiles/{deepseek,kimi}.yaml`, 해당 fixture/expected, `tests/replay/test_deepseek_kimi.py`. Modify factory.py.

**Interfaces:** Task 4의 ProviderProfile/OpenAIChatAdapter를 그대로 사용한다. 모델별 옵션·기능·사용량·후속 호출 차이만 프로필과 최소 어댑터 확장으로 표현한다. 새로운 공통 generate 메서드를 만들지 않는다.

- [ ] **Step 1:** 공식 문서에서 정확한 모델 ID, reasoning 동작, 도구 후속 입력, 사용량/캐시 필드를 분석해 두 프로필을 기록한다. 확인하지 않은 모델명이나 SDK 지원을 기본값으로 넣지 않는다.
- [ ] **Step 2:** 두 프로필에 공통 입력 변환·텍스트·도구 왕복·스트리밍·사용량 fixture를 추가한다. `test_native_reasoning_state_survives_tool_result`, `test_cached_input_is_counted_once`, `test_unsupported_option_is_not_dropped`의 기대 결과를 공급사별로 적는다. reasoning이 필요 없는 모델/옵션은 그 조건을 구분한다.
- [ ] **Step 3:** `uv run pytest tests/replay/test_deepseek_kimi.py -q`로 실패를 확인하고 프로필/factory를 구현한다. Provider 고유 필드는 provider_state에 보존하고 사용자 text에 섞지 않는다. 각기 다른 native 필드 의미를 공통 값으로 임의 축약하지 않는다.
- [ ] **Step 4:** 두 프로필의 전체 재생 및 공통 계약 테스트를 실행한다. 같은 공통 도구 왕복 request를 로컬/DeepSeek/Kimi에 적용하고 차이는 native 요청 fixture에서만 나타나는지 확인한다.
- [ ] **Step 5:** 분석·프로필·fixture·검증 상태를 함께 저장하고 통과 후 커밋한다: `feat: add DeepSeek and Kimi compatibility profiles`.

## Task 6: OpenAI Responses·Grok 어댑터

**Files:** Create `src/llm_provider_wrapper/adapters/openai_responses.py`, `src/llm_provider_wrapper/profiles/{openai,grok}.py`, `docs/providers/{openai,grok}.md`, `tests/profiles/{openai,grok}.yaml`, 해당 fixture/expected, `tests/replay/test_responses.py`. Modify factory.py.

**Interfaces:** `OpenAIResponsesAdapter(config, profile, sdk_client=None)`는 Task 2 Protocol을 구현한다. Chat API 변환기를 억지로 사용하지 않고 Responses item/event를 직접 변환한다. 공통 메시지의 provider_state에는 해당 assistant 응답의 재생에 필요한 native items만 저장한다.

- [ ] **Step 1:** 두 공급사의 실제 지원 규격을 분석한다. client-managed 대화 기록으로 일반 대화와 도구 왕복을 구성하고, 고유 reasoning 항목 등 stateless replay에 필요한 API 옵션을 문서로 확인한다. 서버 저장 response_id에만 의존하는 기록을 공통 대화로 표현하지 않는다.
- [ ] **Step 2:** 공통 입력 → instructions/input/tools 매핑, output text/function call/reasoning item → 공통 메시지, response 완료/제한/차단 이벤트의 fixture를 작성한다. `test_tool_roundtrip_replays_native_items_once`에서 reasoning/tool item 손실과 중복 전송을 모두 검사한다.
- [ ] **Step 3:** `test_responses_stream_completion_has_final_usage`, `test_cached_reasoning_details_do_not_inflate_total`, `test_grok_unsupported_tool_is_rejected`를 작성하고 `uv run pytest tests/replay/test_responses.py -q`로 실패를 확인한다.
- [ ] **Step 4:** 어댑터/프로필/factory를 구현한다. 공급사 내장 도구는 이번 공통 함수 도구와 혼동하지 않고 명시 미지원으로 둔다. 응답 native items와 공통 콘텐츠가 같은 메시지를 중복 전송하지 않도록 한다.
- [ ] **Step 5:** OpenAI/Grok 프로필의 입력·출력·스트림·도구·사용량 재생과 공통 테스트 통과 후 커밋한다: `feat: add OpenAI Responses and Grok adapters`.

## Task 7: Anthropic 네이티브 요청·콘텐츠·사용량

**Files:** Create `src/llm_provider_wrapper/adapters/anthropic_messages.py`, `src/llm_provider_wrapper/profiles/anthropic.py`, `docs/providers/anthropic.md`, `tests/profiles/anthropic.yaml`, 해당 fixture/expected, `tests/replay/test_anthropic.py`. Modify factory.py.

**Interfaces:** `AnthropicMessagesAdapter(config: ProviderConfig, profile: ProviderProfile, sdk_client: Any | None=None)`는 동일한 ProviderAdapter를 구현한다. 네이티브 thinking 블록/서명 등 재생에 필요한 상태와 콘텐츠 순서를 보존한다. max_tokens 필수 조건은 분석한 모델 프로필에 따라 검증하고 미지정 요청을 조용히 잘라내지 않는다.

- [ ] **Step 1:** SDK/모델별 요청·도구/캐시/사용량/스트림 규격을 공식 문서로 분석한다. 출력 제한이 필수면 요청 또는 ProviderConfig.default_max_output_tokens에서 명시해야 하며 둘 다 없으면 전송 전에 거부한다. 예제 요청에는 제한을 명시한다. 자동 temperature/top_p를 넣지 않는다.
- [ ] **Step 2:** 시스템 필드 분리, user/assistant/tool 결과 매핑, text/tool_use/thinking 순서, input_json_delta, stream 시작/종료 usage 병합의 native fixture와 기대값을 작성한다. `test_thinking_signature_replayed_once`와 `test_tool_result_preserves_call_id`를 포함한다.
- [ ] **Step 3:** `test_cache_usage_is_normalized_without_double_counting`: 서로 분리된 input=10/cache_read=20/cache_write=30/output=5 fixture는 common input=60/total=65. 상세 cache_write 중 하위 세부값을 다시 더하지 않음. `test_missing_usage_stays_none`, `test_zero_usage_stays_zero`, `test_stream_tail_updates_output_only`를 추가한다. 이 수치는 테스트용이며 실제 필드 의미는 분석 근거와 함께 적용한다.
- [ ] **Step 4:** `uv sync --group dev --extra all` 후 `uv run pytest tests/replay/test_anthropic.py -q`의 실패를 확인하고 어댑터/프로필을 구현한다. sdk는 lazy import하고 SDK 내부 재시도 0을 확인한다. 원본 usage는 보존하며 최종 입력/출력의 정의가 다른 경우 매핑 공식을 문서화한다.
- [ ] **Step 5:** 캐시·추론·도구 상태와 공통 계약 검증 통과 후 커밋한다: `feat: add native Anthropic adapter and token mapping`.

캐시 매핑 fixture의 수치 계약:

```python
async def test_cache_usage_is_normalized_without_double_counting():
    result = await run_replay("anthropic", "separate_cache_usage")
    assert result.request_matches is True
    assert result.response.usage.input_tokens == 60
    assert result.response.usage.output_tokens == 5
    assert result.response.usage.total_tokens == 65
```

## Task 8: Gemini 네이티브 요청·파트·대화 상태

**Files:** Create `src/llm_provider_wrapper/adapters/gemini_native.py`, `src/llm_provider_wrapper/profiles/gemini.py`, `docs/providers/gemini.md`, `tests/profiles/gemini.yaml`, 해당 fixture/expected, `tests/replay/test_gemini.py`. Modify factory.py.

**Interfaces:** `GeminiNativeAdapter(config, profile, sdk_client=None)`는 동일한 ProviderAdapter를 구현한다. 정확한 SDK 호출 메서드는 이 작업 시작 시 공식 문서와 잠근 SDK 버전에서 확인한다. 일반 함수 호출은 앱이 실행하도록 SDK의 자동 함수 실행을 끈다.

- [ ] **Step 1:** 해당 모델의 system instruction, contents/parts, 함수 선언/함수 결과, 역할, thinking 상태/서명, 사용량과 스트림 규격을 분석하고 프로필을 작성한다.
- [ ] **Step 2:** 공통 입력의 parts 순서와 도구 정의/결과가 native 요청 기대값과 일치하는 테스트를 작성한다. `test_signature_survives_serialized_tool_roundtrip`, `test_sdk_never_executes_user_tools`, `test_multiple_parts_keep_order`, `test_safety_block_maps_to_blocked`를 포함한다.
- [ ] **Step 3:** `test_reasoning_tokens_are_included_exactly_once`, `test_cache_tokens_are_subset_when_reported_as_subset`, `test_unknown_usage_semantics_preserves_raw_and_none`, `test_stream_closes_native_async_resources`를 작성한다. total이 보이는 후보 텍스트 토큰보다 큰 경우 분석한 reasoning 의미를 반영하되 근거 없는 합계를 만들지 않는다.
- [ ] **Step 4:** `uv run pytest tests/replay/test_gemini.py -q`의 실패를 확인하고 구현한다. function call에 ID가 없는 경우 하나의 대화 내에서 안정적 공통 ID를 발급하고 대응관계를 상태에 보존한다. native ID가 있는 경우 덮어쓰지 않는다.
- [ ] **Step 5:** Gemini 입력·출력·서명·토큰 및 여섯 공급사의 회귀 테스트 통과 후 커밋한다: `feat: add native Gemini adapter and conversation state`.

## Task 9: 원본 관찰 도구·live 검증·사용량 보고서

**Files:** Create `tools/{__init__,provider_probe}.py`, `tests/helpers/{probe,reporting}.py`, `tests/contracts/test_probe.py`, `tests/integration/test_provider_profiles.py`, `.env.example`, `docs/support-matrix.md`. Modify tests/conftest.py, 프로필/분석 문서.

**Interfaces:** `async run_probe(profile: TestProfile, scenarios: list[str], *, mode: Literal["replay", "live", "local"]="replay") -> ProbeReport`는 호출 한도를 공유하는 순차 시나리오를 실행한다. `ProbeReport`는 조합/버전/시점, 시나리오 결과·사유, 시도 수, 확인 토큰·미확인 시도 수, 요청/응답 차이를 제공한다. fixture 수집은 HTTP/SDK 관찰 경계에 연결하며 raw 캡처는 비밀값 정제 후 opt-in 저장한다.

- [ ] **Step 1:** fake SDK로 `test_probe_requires_explicit_live_flag`, `test_probe_counts_tool_followups_against_limit`, `test_probe_missing_credentials_reports_not_run`, `test_capture_removes_auth_and_identifiers`, `test_synthetic_fixture_never_promotes_live_status`를 작성한다. --run-live가 없는 실행은 키가 있어도 실제 전송 0회다.
- [ ] **Step 2:** 보고서 테스트에서 passed/failed/unsupported/not_run을 구분한다. 도구 지원 프로필에서 호출이 안 나오면 failed, 미지원 시나리오는 unsupported, 실행하지 않은 경우 not_run이어야 한다. 각 기본/상세 토큰은 확인 범위를 함께 표시한다.
- [ ] **Step 3:** `uv run pytest tests/contracts/test_probe.py -q`의 실패를 확인하고 도구/보고서를 구현한다. CLI는 `python -m tools.provider_probe --profile <yaml> [--live | --local] [--capture-dir <path>]`이며 기본은 오프라인 재생이다. 실제 모드에서 profile의 필수 limits를 지키고 SDK/클라이언트 재시도를 모두 끈다. 수집 파일은 기본 reports/ 아래에 두어 Git에서 제외한다.
- [ ] **Step 4:** 다음 명령을 문서화하고 fake transport로 opt-in 동작을 먼저 검증한다: `uv run python -m tools.provider_probe --profile tests/profiles/fake.yaml`; 실제 모드는 `uv run pytest -m live --run-live --profile tests/profiles/<provider>.yaml -q`, 로컬은 `uv run pytest -m local --run-local --profile tests/profiles/<server>.yaml -q`. 둘 다 활성화되지 않으면 수집 시나리오도 실제 호출하지 않는다.
- [ ] **Step 5:** 사용자에게 허용된 키/서버와 호출 한도가 있는 경우에만 실제 검증을 실행한다. 없으면 보고서에 not_run 사유를 기록한다. 공식 문서/합성 재생/수집 재생/실제 검증 열을 분리해 지원 매트릭스를 갱신한다. 도구·회귀 테스트 통과 후 커밋한다: `feat: add model onboarding probe and verification reports`.

## Task 10: FastAPI JSON·SSE와 도구 왕복 예제

**Files:** Create `examples/fastapi_app/{__init__,app,schemas}.py`, `examples/tool_roundtrip.py`, `tests/fastapi/{test_chat,test_sse,test_lifecycle}.py`. Modify pyproject.toml의 fastapi extra와 docs/provider-onboarding.md.

**Interfaces:** `create_app(client_factory: Callable[[], LLMClient]) -> FastAPI`는 lifespan에서 한 클라이언트를 만들고 종료 시 닫는다. `/chat`과 `/chat/stream`은 공개 요청 body를 GenerateRequest로 변환하며 ProviderConfig를 body에서 받지 않는다. 응답 DTO는 text/안전한 도구 정보/종료 사유/사용량만 포함하고 provider_state와 SDK raw 응답은 기본 제외한다.

- [ ] **Step 1:** ASGI+fake adapter 테스트로 두 경로에 같은 입력을 보내 request 내용이 같은지 확인한다. `test_request_cannot_override_endpoint_or_credentials`, `test_native_state_not_exposed`, `test_lifespan_closes_client_once`, `test_concurrent_runs_keep_usage_separate`를 작성한다.
- [ ] **Step 2:** SSE 테스트에서 한글·줄바꿈·텍스트/도구 조각·완료 이벤트를 JSON으로 복원하고 원본과 비교한다. `test_disconnect_closes_provider_stream`과 `test_midstream_error_is_safe_sse_event`를 작성한다. 오류 본문에 비밀값이 없고 response_completed를 성공처럼 내보내지 않는지 확인한다.
- [ ] **Step 3:** `uv sync --group dev --extra all --extra fastapi` 후 `uv run pytest tests/fastapi -q`로 실패를 확인하고 예제를 구현한다. SSE iterator의 `async with client.stream(request)`와 취소 전파를 유지한다. HTTP 연결마다 새 사용량 기록 범위를 만들고 공유 클라이언트에 대화 기록을 보관하지 않는다.
- [ ] **Step 4:** tool_roundtrip 예제는 allowlist의 가짜 도구만 실행하고 응답 message(provider_state 포함)를 기록에 추가한 뒤 ToolResultBlock으로 후속 generate를 호출한다. JSON 파싱 실패/불완전 호출은 실행하지 않는다. fake adapter로 두 모델 호출의 사용량이 합산되는 테스트를 추가한다.
- [ ] **Step 5:** FastAPI/SSE/도구 예제와 전체 오프라인 테스트 통과 후 커밋한다: `docs: add tested FastAPI streaming and agent tool examples`.

## Task 11: 패키지 독립성·CI·적용 가이드와 최종 검증

**Files:** Create `README.md`, `.github/workflows/tests.yml`, `tests/packaging/test_install.py`. Modify pyproject.toml, uv.lock, 공개 exports, docs/provider-onboarding.md, docs/support-matrix.md, .gitignore.

**Interfaces:** 설치된 기본 패키지는 SDK/FastAPI 없이 데이터 계약과 가짜 주입 클라이언트를 import할 수 있다. 미설치 transport 선택 시 `MissingDependencyError`에 필요한 extra 이름을 안전하게 제공한다. README의 공개 API는 실제 export와 일치해야 한다.

- [ ] **Step 1:** 깨끗한 venv에서 base wheel만 설치했을 때 import 가능, 없는 SDK를 선택하면 필요한 extra 안내, 모든 SDK를 암묵 import하지 않음을 확인하는 실패 테스트를 작성한다. 독립 설치 테스트는 명시 packaging 단계에서 실행해 불필요한 반복 네트워크 설치를 피한다.
- [ ] **Step 2:** 패키지 metadata/선택 의존성/타입 파일을 정리한다. CI는 Python 3.14을 사용하고 키 없이 contract/replay/FastAPI/lint/type/build를 실행한다. live/local은 기본 CI에서 실행하지 않는다. 추가한 공통 블록/필드의 호환성 및 의미 변경 시 버전 정책을 README에 명시한다.
- [ ] **Step 3:** README에 설치, 설정 변경만으로 Provider 교체, 공통 입력 예제, stream context manager, 토큰 None/0/상세항목 의미, 사용량 콜백, 모델 추가 절차, 멀티모달 확장 경계, 실제 검증 여부를 문서화한다. 비용 엔진·임베딩·도구 실행은 현재 제공 기능처럼 쓰지 않는다.
- [ ] **Step 4:** `uv run ruff check .`, `uv run mypy src/llm_provider_wrapper`, `uv run pytest -m 'not live and not local' -q`, `uv build`를 실행한다. 새 venv의 wheel 기본 설치/선택 extra 설치 검증을 수행하고 명령/실제 결과를 기록한다. 통과하지 않은 검증은 완료라고 쓰지 않는다.
- [ ] **Step 5:** 지원 매트릭스에서 여섯 공급사와 generic/Ollama/vLLM/LM Studio의 분석/재생/실제 검증 상태를 확인한다. 키/서버가 없어 실제 검증을 못 한 항목은 그대로 표시한다. 결과를 검토하고 Git 사용 가능 시 커밋한다: `build: package provider wrapper and document verified support`.

## 설계 요구사항 추적

| 설계 요구 | 구현 작업 | 검증 근거 |
|---|---|---|
| 공통 입력·출력, 옵션 의미, 타입 확장 | 1·2·4~8 | 요청 기대 fixture, 응답 재생, unknown/unsupported 검증 |
| 비동기·스트림 수명·순서·취소 | 2·4·6~8·10 | 중단/취소 close, 조각/종료 이벤트, SSE |
| 도구 결과와 native 연속성 상태 | 1·2·4~8·10 | 직렬화, endpoint/digest 경계, 도구 왕복 |
| 토큰·캐시·추론·불완전 사용량 | 1·2·4~9 | 각 공급사 공식 기반 fixture, 시도 멱등 집계 |
| 여섯 Provider와 로컬 호환 서버 | 4~8 | 프로필별 공통 계약/재생 및 가능한 실제 검증 |
| 추가 모델의 사전 분석과 검증 환경 | 3·4~9·11 | 분석 템플릿, profile, 원본/기대값, probe/지원 매트릭스 |
| FastAPI의 DI·공유 클라이언트·상태 분리 | 10 | lifespan, 동시 요청, 입력 경계, SSE 해제 |
| 선택 SDK·독립 설치·사용 가이드 | 1·11 | base wheel import, extras, CI/build |

## 구현계획 자체 검토 결과

- 입력 변환과 출력 정규화를 별도 검사하며 응답 테스트만으로 전체 호환성을 주장하지 않는다.
- 공통 함수 도구 지원과 실제 실행 책임을 분리했다. 에이전트 도구 왕복 예제까지 완료 조건에 포함했다.
- 사용량 타입을 첫 작업에서 정의하고, 시도 집계를 가짜 Provider 단계부터 검증해 Provider 추가 후 누락되지 않게 했다.
- 모델 추가 분석/재생 기반은 첫 실제 어댑터보다 앞선다. 매 어댑터 작업의 첫 단계에서 해당 공급사 분석을 수행한다.
- 버전/모델 ID/실제 사용량/실제 검증 결과를 임의로 미리 기입하지 않는다. 현재는 문서 계획이며 구현 테스트를 실행한 상태가 아니다.

## 실행 인계

권장 방식은 이 채팅에서 작업 1부터 순서대로 직접 구현하는 것이다. 타입·스트리밍·프로필 간 의존성이 있어 한 구현 흐름으로 진행하는 편이 적절하다. 분리된 작업별 구현과 독립 검토를 원하면 subagent 방식도 선택할 수 있다. 구현 시작 전 이 계획의 범위와 실행 방식을 확인하고, 실제 구현 시 해당 실행 스킬을 적용한다.
