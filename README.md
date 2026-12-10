# LLM Provider Wrapper

Python 3.14 이상에서 사용하는 비동기 LLM 라이브러리입니다. **입력과 출력 모두** 공통 계약으로 다룹니다. 에이전트는 `GenerateRequest`를 작성하고, Provider 어댑터가 요청·응답·스트리밍·사용량을 변환합니다.

첫 버전 대상은 OpenAI, Anthropic, Gemini, Grok, DeepSeek, Kimi 및 로컬 OpenAI 호환 서버입니다. 합성·실측 응답 재생과 지정 모델의 실제 API 검증을 제공합니다. OpenAI·Anthropic·Gemini·Grok·Kimi는 실제 검증을 통과했고 DeepSeek는 잔액 부족으로 생성 검증이 막혔습니다. [실제 검증 결과](docs/live-verification-2026-12-10.md)와 [지원 현황](docs/support-matrix.md)을 확인하세요.

## 설치

개발 환경에는 uv가 필요합니다.

```sh
uv sync --python 3.14 --all-extras --group dev
```

다른 에이전트 프로젝트에서는 이 저장소를 로컬 의존성으로 설치합니다. 아직 PyPI에 배포하지 않았습니다.

```sh
pip install "/absolute/path/to/llm_provider_wrapper[all]"
```

선택 의존성은 `openai`, `anthropic`, `gemini`, `all`, `fastapi`입니다. 기본 의존성은 Pydantic과 jsonschema입니다. Grok·DeepSeek·Kimi·로컬 호환 서버에는 `openai` extra를 사용합니다.

## 공통 호출

```python
import asyncio
from llm_provider_wrapper import (
    GenerateRequest, Message, ProviderConfig, TextBlock, create_client,
)

async def main():
    config = ProviderConfig(
        provider="local",
        model="your-installed-model-id",
        base_url="http://localhost:11434/v1",
        server_profile="ollama",
        capabilities={"stream": "supported"},  # 실제 모델/서버에서 확인한 기능
    )
    request = GenerateRequest(
        system="Answer clearly.",
        messages=[Message(role="user", content=[TextBlock(text="안녕하세요")])],
        max_output_tokens=256,
        run_id="my-agent-run",
    )
    async with create_client(config) as client:
        response = await client.generate(request)
        print(response.text)
        print(response.usage)

asyncio.run(main())
```

연결 설정은 변경 불가입니다. Provider·모델·주소를 바꿀 때는 새 ProviderConfig와 클라이언트를 만드세요. 클라우드는 provider/model을 지정하고 해당 키를 환경변수로 설정합니다. 로컬 모델을 다른 클라우드로 자동 전환하지 않습니다.

| provider | 기본 transport | 키 환경변수 |
|---|---|---|
| openai | openai_responses | OPENAI_API_KEY |
| anthropic | anthropic_messages | ANTHROPIC_API_KEY |
| gemini | gemini_native | GEMINI_API_KEY 또는 GOOGLE_API_KEY |
| grok | openai_responses | XAI_API_KEY |
| deepseek | openai_chat | DEEPSEEK_API_KEY |
| kimi | openai_chat | MOONSHOT_API_KEY |
| local | openai_chat | 필요 시 config.api_key |

키는 `ProviderConfig(api_key=...)`로도 전달할 수 있습니다. `.env`는 자동으로 로드하지 않습니다. 모델 ID는 명시해야 하며 모델 alias가 변경되면 재검증하세요.

OpenAI의 기본값은 Responses API이며 `ProviderConfig(provider="openai", model="...", transport="openai_chat")`로 Chat Completions를 선택합니다. 공통 요청과 응답 타입은 동일합니다.

같은 요청 형식을 재사용할 수 있지만 모델의 기능·옵션·생성 결과·토큰 수가 같다는 의미는 아닙니다. 도구 지원은 `capabilities={"tools": "supported"}`처럼 검증한 경우 선언합니다. 알 수 없거나 미지원인 기능은 오류로 알리고 입력을 조용히 삭제하지 않습니다. 모델별로 무시되는 샘플링 옵션도 프로필에서 거부합니다.

## Reasoning 제어

에이전트에서도 `GenerateRequest`의 공통 필드로 추론을 설정합니다.

```python
from llm_provider_wrapper import ReasoningConfig, get_reasoning_capabilities

request = GenerateRequest(
    messages=[Message(role="user", content=[TextBlock(text="계획을 세워줘")])],
    reasoning=ReasoningConfig(enabled=True, effort="low"),
    max_output_tokens=2048,
)
# off: ReasoningConfig(enabled=False)
# 공급사 기본값 유지: reasoning 생략 또는 None
support = get_reasoning_capabilities(config)  # 모델별 off/강도/예산 지원 조회
```

OpenAI Chat/Responses 모두 같은 공통 필드를 사용합니다. 지원하지 않는 off·강도·예산과 native 옵션 충돌은 전송 전에 거부합니다. 미등록 모델과 로컬 서버는 추론 제어를 미확인으로 처리합니다. 추론 토큰은 출력 토큰에 포함되므로 별도로 더하지 않습니다. [모델별 지원과 사용법](docs/reasoning.md)을 확인하세요.

## 구조화된 출력

```python
from pydantic import BaseModel

class Decision(BaseModel):
    action: str
    reason: str

# request에는 output_format을 생략합니다.
result = await client.generate_parsed(request, Decision)
if result.parsed is not None:
    print(result.parsed.action)
else:
    print(result.response.structured_output.status)
```

JSON Schema를 직접 쓰려면 `GenerateRequest(output_format=OutputFormat(json_schema=...))` 또는 `OutputFormat.from_pydantic(Decision)`을 사용합니다. 최종 응답의 `structured_output`에서 검증 상태와 데이터를 확인합니다. 스트림도 완료 이벤트에서 같은 검증을 적용합니다.

기본 `json_schema`는 native 스키마 출력을 요구합니다. DeepSeek/Kimi의 확인된 JSON 모드는 `generate_parsed(request, Decision, mode="json_object")`로 명시합니다. 미지원 방식을 자동 전환하지 않습니다. 거절·출력 잘림·도구 호출·검증 실패를 구분하고 실제 사용량을 유지하며 자동 재요청하지 않습니다. [상세 사용법과 모델별 차이](docs/structured-output.md)를 확인하세요.

## 통합 모델 프로필

모델·기능·reasoning·출력 형식·샘플링 제한은 `src/llm_provider_wrapper/registry.json`에서 관리합니다. `list_providers()`, `list_model_profiles()`, `get_model_profile(config)`로 조회하고 외부 프로젝트는 `register_model_profile(...)`로 검증한 로컬 모델을 추가할 수 있습니다. 화면도 같은 데이터를 사용합니다. [프로필 추가 절차](docs/model-registry.md)를 확인하세요.

## 스트리밍

```python
async with client.stream(request) as events:
    async for event in events:
        if event.type == "text_delta":
            print(event.text, end="")
        elif event.type == "response_completed":
            print(event.response.usage)
```

`stream()` 호출 자체는 await하지 않습니다. 조기 종료에도 연결을 닫도록 `async with`를 사용하세요. 직접 순회하면 종료 시 `aclose()`를 호출해야 합니다. 이벤트는 response_started/text_delta/tool_call_delta/usage_updated/response_completed입니다. usage_updated는 **누적 스냅샷**이며 반복 합산하지 않습니다. 스트림 중 오류는 공통 예외로 전파합니다.

## 도구와 대화 상태

도구 정의는 `ToolDefinition`, 선택은 `ToolChoice`, 결과 입력은 `ToolResultBlock`입니다. Wrapper는 도구를 실행하지 않습니다. 앱이 이름·인자·실행 권한을 확인한 뒤 실행합니다. `parse_error`가 있거나 `complete=False`이면 실행하지 마세요.

Chat/Responses에서는 `is_error=True`인 도구 결과를 `{"is_error": true, "content": "원본 결과"}` JSON 문자열로 전달합니다. Chat이 보존할 수 없는 텍스트/도구 혼합 순서는 전송 전에 거부합니다. 과거 도구 호출 이력도 도구 지원 검사 대상입니다.

응답의 `message`를 그대로 대화 기록에 추가하고 도구 결과를 뒤에 붙입니다. `Message.model_dump_json()`/`model_validate_json()` 왕복은 공급사 후속 호출에 필요한 서명·추론 상태도 보존합니다. 이 상태는 사용자에게 표시할 텍스트와 분리되며 Provider/transport/model/엔드포인트에 묶입니다. 상태가 있는 메시지를 다른 연결로 옮기거나 콘텐츠만 수정하면 거부합니다.

[도구 왕복 예제](examples/tool_roundtrip.py)는 부작용 없는 가짜 weather 도구와 실행 단계 제한을 제공합니다. 첫 도구를 강제한 경우 후속 호출은 auto로 바꿔 최종 응답을 허용합니다.

## 토큰 사용량

`input_tokens`, `output_tokens`, `total_tokens`와 캐시 읽기·쓰기·추론 상세를 제공합니다.

Gemini의 도구 결과 프롬프트 토큰은 입력에 포함합니다. 총량만 보고되면 총량은 유지하고 세부 입력·출력은 None, completeness는 partial로 표시합니다. 완료된 `status=failed` 응답은 오류 코드와 보고된 사용량을 보존하며 자동 재전송하지 않습니다.

- 미제공 값은 `None`이며 보고된 0과 구분합니다.
- 캐시/추론 상세는 기본 토큰에 다시 더하지 않습니다. 원본 usage 필드는 `provider_usage`에 보존합니다.
- source는 reported/estimated/unavailable이며 첫 버전은 추정치를 만들지 않습니다.
- completeness는 complete/partial/unavailable입니다. 스트림 중단과 사용량을 모르는 실패 요청은 전체 실측으로 표시하지 않습니다.
- 토큰 수는 비용이 아닙니다. 요금표·추정 비용·강제 예산 차단은 이번 범위에 없습니다.

```python
from llm_provider_wrapper import UsageAccumulator

ledger = UsageAccumulator()
async def record(attempt):
    ledger.record(attempt)  # 또는 앱 DB에 attempt_id 기준으로 저장

async with create_client(config, on_attempt=record) as client:
    response = await client.generate(request)
summary = ledger.summary(run_id="my-agent-run")
```

재시도와 도구 후속 요청은 각각 집계합니다. attempt_id 기록은 멱등이며 사용량 미확인 시도 수와 필드별 확인 건수를 제공합니다. 콜백 실패는 모델 응답을 유지하면서 diagnostics로 알립니다. 기본 재시도는 1회 시도이며 SDK 내부 재시도는 끕니다. 여러 서버 워커의 영속 집계는 앱 DB에서 관리하세요.

## FastAPI 적용

### 브라우저에서 직접 테스트

저장소 루트에서 다음 명령을 실행하고 **http://127.0.0.1:8765**를 여세요.

```sh
uv sync --python 3.14 --all-extras --group dev
uv run python -m tools.playground
# 이미 준비된 가상환경: .venv/bin/python -m tools.playground
```

테스트 화면 실행 명령은 루트의 `.env`를 읽습니다. 기존 환경변수가 우선하며, 라이브러리 자체는 `.env`를 자동 로드하지 않습니다. 포트는 `--port 8766`, 환경 파일은 `--env-file /path/to/.env`로 바꿀 수 있습니다.

1. Provider와 모델을 선택합니다. 모델 목록 새로고침과 모델 ID 직접 입력을 지원합니다.
2. OpenAI는 **Responses API / Chat Completions** 중 사용할 형식을 선택합니다.
   Reasoning 기본값/On/Off와 모델별 추론 강도를 선택합니다. 예산 방식 모델은 토큰 예산을 입력할 수 있습니다. JSON과 설정은 양방향으로 동기화됩니다.
3. 공통 요청 JSON을 편집하거나 기본 대화·도구 호출·다중 대화 프리셋을 선택합니다.
   구조화 출력은 **JSON 추출** 프리셋과 **출력 형식** 선택을 사용하고 공통 요청에서 스키마를 편집합니다. 결과에는 검증 상태와 검증된 데이터가 표시됩니다.
4. 실행하면 **공통 요청 → 실제 HTTP 요청 → Provider 원본 응답 → 공통 응답**을 비교할 수 있습니다. 입력·출력·추론·총 토큰과 소요 시간도 표시됩니다.

각 실행은 실제 API를 호출하므로 요금이 발생할 수 있습니다. 도구 프리셋은 도구 호출을 확인하며 도구를 실행하지 않습니다. **실시간 스트림**은 답변·도구 인자·이벤트 타임라인을 도착 즉시 표시하고 중단 시 부분 결과를 보존합니다. [스트림 사용법과 API](docs/live-stream.md)를 참고하세요. 결과 복사와 JSON 내보내기를 지원합니다.

키와 서버 주소는 서버에서만 설정하며 화면의 인증값은 마스킹됩니다. 로컬 서버는 `.env`의 `LOCAL_BASE_URL`(기본 `http://localhost:11434/v1`), `LOCAL_MODEL`, 필요하면 `LOCAL_API_KEY`로 지정합니다. 이 화면은 로컬 개발용이고 기본 바인딩은 `127.0.0.1`입니다.

### 에이전트 API 서버 예제

```sh
export LLM_PROVIDER=local
export LLM_MODEL=your-installed-model-id
export LLM_BASE_URL=http://localhost:11434/v1
uv run uvicorn examples.fastapi_app.app:app
```

예제는 lifespan에서 클라이언트를 만들고 DI로 재사용합니다. `/chat`은 JSON, `/chat/stream`은 SSE입니다. HTTP body가 서버 주소·키를 변경하지 못하며 원본 응답/연속성 상태는 외부에 자동 노출하지 않습니다. HTTP 예제는 텍스트 대화용이며 도구 실행·native 상태 보관은 앱 내부에서 [에이전트 예제](examples/tool_roundtrip.py)처럼 연결합니다. 클라이언트 연결 해제 시 스트림을 닫습니다.

## 새 모델 분석과 테스트

[분석 템플릿](docs/providers/_template.md)과 [추가 절차](docs/provider-onboarding.md)를 사용합니다. 공식 규격 분석 → 공통 입력/출력 매핑 → 원본 fixture → 독립 기대값 → 공통 계약/실제 연결 검증 순서입니다.

```sh
uv build
uv run pytest -q
uv run ruff check .
uv run mypy src/llm_provider_wrapper
uv run python -m tools.provider_probe --profile tests/profiles/openai.yaml
```

기본 테스트는 네트워크를 차단합니다. wheel 테스트는 별도 환경에 기본 의존성만 준비해 SDK 없이 레지스트리 조회와 스키마 검증이 가능한지 검사합니다. fixture 검증을 실제 모델 검증으로 표시하지 않습니다.

실제 연결은 키·정확한 모델·기능 선언과 프로필 limits를 확인한 후 명시적으로 실행합니다. 현재 프로필의 `m`은 합성 식별자입니다. `OPENAI_MODEL` 등의 환경변수나 YAML을 바꾸세요.

```sh
uv run pytest -m live --run-live --profile tests/profiles/openai.yaml -q
uv run pytest -m local --run-local --profile tests/profiles/ollama.yaml -q
uv run python -m tools.provider_probe --profile tests/profiles/openai.yaml --live --scenario tools --capture-dir reports/openai
```

모든 후속 요청을 포함한 시도 한도·출력 제한·타임아웃을 적용합니다. 수집 도구의 `--capture-dir`은 헤더를 저장하지 않고 민감 필드를 정제하며, 생성 내용은 합성 테스트 프롬프트만 사용합니다. 캡처 원본과 기대값은 검토 후 별도로 fixture에 반영하세요. 결과는 passed/failed/unsupported/not_run을 구분하고 모델·SDK·서버 버전과 검증일을 남깁니다.

요청 모델은 requested_model, 응답에서 관찰한 모델은 observed_models에 별도로 기록합니다. unknown 지원은 not_run이며, usage 시나리오는 기본 입력·출력·총량을 확인하지 못하면 통과로 표시하지 않습니다. 스트림의 block_index는 최종 message.content의 공개 블록 인덱스이며 숨겨진 추론 블록은 세지 않습니다.

## 확장 경계

현재 콘텐츠 블록은 텍스트·도구 호출·도구 결과입니다. 향후 이미지/오디오/비디오/파일을 타입 union에 추가하고 입력 지원과 출력 생성을 별도로 선언할 수 있습니다. 이미지·오디오 사용량은 토큰에 임의 환산하지 않고 별도 상세 사용량으로 확장합니다. 임베딩은 별도 작업 인터페이스로 분리할 예정입니다.

공개 계약은 SemVer를 따릅니다. 새 선택 필드/블록은 minor 변경으로 문서화하고, 의미 변경·필수 필드 추가·삭제는 호환성 변경으로 취급합니다. 현재 0.x에서는 호환성 변경을 minor 버전에 명시합니다. 알 수 없는 블록은 거부하므로 새 타입을 사용하려면 지원 버전으로 업데이트해야 합니다.

공통 입력 캐시는 [`PromptCacheConfig(mode="auto")`](docs/prompt-cache.md)로 요청합니다. 모델별 지원 TTL·키를 검증하며 Provider Lab의 **캐시 반복 테스트** 프리셋과 읽기/쓰기/재사용률 표시로 확인할 수 있습니다. [실제 캐시 적중 검증 결과](docs/cache-verification-2026-12-10.md)에는 OpenAI 두 API와 Anthropic/Gemini/Grok/Kimi 결과를 기록했습니다.
