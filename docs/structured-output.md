# JSON Schema와 Pydantic 공통 출력

`GenerateRequest.output_format`을 지정하면 각 Provider의 native 출력 옵션으로 변환하고, 최종 텍스트를 로컬에서 검증합니다. 기존 text/도구/usage/attempts는 유지합니다. 출력 형식을 생략하면 기존 호출 동작을 유지합니다.

## Pydantic 객체로 받기

```python
from pydantic import BaseModel
from llm_provider_wrapper import GenerateRequest, ProviderConfig, create_client

class Location(BaseModel):
    city: str
    country: str

async def extract_location():
    request = GenerateRequest(
        messages=[{"role": "user", "content": [{"type": "text", "text": "서울은 대한민국의 수도입니다."}]}],
        max_output_tokens=1024,
    )
    async with create_client(ProviderConfig(provider="openai", model="gpt-5.4-mini")) as client:
        result = await client.generate_parsed(request, Location)
    if result.parsed is not None:
        print(result.parsed.city)
    else:
        print(result.response.structured_output.status)
    print(result.response.usage)
```

`generate_parsed`는 요청의 output_format을 직접 생성하므로 원래 요청에 output_format을 함께 지정하면 오류입니다. Pydantic의 사용자 validator도 적용합니다. 검증 실패 시 parsed=None이며 response.structured_output.status=invalid입니다. 문자열 숫자를 정수로 바꾸는 등 암묵적인 scalar 형 변환을 하지 않습니다.

## JSON Schema로 받기

```python
from llm_provider_wrapper import GenerateRequest, OutputFormat

output = OutputFormat(
    name="location",
    json_schema={
        "type": "object",
        "properties": {"city": {"type": "string"}, "country": {"type": "string"}},
        "required": ["city", "country"],
        "additionalProperties": False,
    },
)
request = GenerateRequest(
    messages=[{"role": "user", "content": [{"type": "text", "text": "서울은 대한민국의 수도입니다."}]}],
    output_format=output,
    max_output_tokens=1024,
)
# response = await client.generate(request)
# if response.structured_output.status == "valid":
#     data = response.structured_output.data
```

입력 스키마는 Draft2020-12이며 root object를 사용합니다. `json_schema` 모드는 객체마다 모든 properties를 required에 나열하고 additionalProperties=false를 명시합니다. `OutputFormat.from_pydantic(Location)`은 복사한 스키마에 이 strict 변환을 적용합니다. 기본값이 있는 필드도 출력에는 필수이며, nullable 필드는 null을 반환할 수 있습니다. default 주석은 제거합니다. 임의 키의 dict, extra=allow, root array/union, 재귀 스키마는 현재 native strict 변환 범위 밖입니다.

스키마 문법, 외부 참조, 미해결 참조, 과도한 깊이와 미지원 format validator는 전송 전에 거부합니다. 내부 $defs/$ref는 지원합니다. 로컬 검증기가 없는 format은 조용히 무시하지 않습니다. Provider마다 JSON Schema 하위집합이 다릅니다. 예를 들어 Claude는 일부 숫자/길이 제약을 지원하지 않으므로 native API 오류가 날 수 있습니다. 스키마 제약을 자동 삭제하거나 모드를 자동 변경하지 않습니다.

## JSON 모드와 native schema 모드

| 공통 type | 의미 | 검증 |
|---|---|---|
| json_schema (기본) | 서버에 스키마 출력 제약을 요청 | 최종 결과를 같은 스키마로 로컬 재검증 |
| json_object | 서버에 JSON 모드를 요청하고 스키마 지시를 native system에 추가 | 형태 제약은 로컬에서 검증 |

DeepSeek/Kimi처럼 현재 native JSON Schema 출력이 확인되지 않은 모델에는 JSON 모드를 명시적으로 사용합니다.

```python
# typed helper
# result = await client.generate_parsed(request, Location, mode="json_object")

# common request / stream
output = OutputFormat.from_pydantic(Location, mode="json_object")
```

JSON 모드는 스키마 강제를 보장하지 않습니다. 원래 system 지시는 유지하고 JSON과 스키마 지시를 덧붙이므로 입력 토큰이 늘어날 수 있습니다. 공통 request는 변경하지 않으며 차이는 Playground 실제 요청 패널에서 확인할 수 있습니다. 모드를 바꿔도 로컬 검증은 생략하지 않습니다.

## 결과 상태

| structured_output.status | data | 에이전트 처리 |
|---|---|---|
| valid | 검증한 객체 | 다음 단계 입력으로 사용 가능 |
| invalid | None | JSON 문법/스키마/Pydantic 검증 실패 확인 |
| refused | None | 모델 거절 처리 |
| incomplete | None | 출력 잘림/미완료 처리 |
| tool_call | None | 기존 도구 호출 흐름으로 처리 |

검증 실패 때문에 자동으로 재호출하지 않습니다. 모델 호출 성공과 출력 검증 성공을 구분합니다. 따라서 invalid 결과에도 실제 usage와 succeeded attempt가 남습니다. errors에는 오류 종류와 경로를 기록하며 입력값이나 Pydantic 사용자 오류 메시지를 복사하지 않습니다. JSON 중복 키와 NaN/Infinity는 invalid입니다.

스트림의 text_delta는 JSON 텍스트 조각입니다. response_completed에서만 structured_output을 검증합니다. 중간 조각을 완성된 객체로 사용하지 마세요. Chat 스트림의 refusal도 최종 refused로 구분합니다.

## Provider별 매핑과 범위

지원 여부는 `get_model_profile(config).output_modes`로 조회합니다. 표의 transport라도 미등록 모델은 사전 거부합니다.

| Provider | native 매핑 | 현재 등록된 방식 |
|---|---|---|
| OpenAI Responses / Grok Responses | text.format | json_schema / json_object |
| OpenAI Chat | response_format | json_schema / json_object |
| Anthropic adaptive 모델 프로필 | output_config.format | json_schema |
| Gemini 등록 모델 | response_mime_type / response_json_schema | json_schema / json_object |
| DeepSeek deepseek-flash, deepseek-v4-pro | response_format | json_object |
| Kimi 등록 모델 | response_format | json_object |
| 로컬/미등록 모델 | 명시적으로 검증한 프로필 필요 | 기본 미확인 |

공통 output_format과 native text/response_format/output_config.format/response_schema 등을 함께 지정하면 충돌 오류입니다. reasoning과 함께 사용하면 Claude output_config.effort와 format을 병합하여 보존합니다. 도구와 출력 형식의 조합은 모델 프로필의 output_with_tools 선언을 따릅니다.

근거(확인일2026-12-10): [OpenAI](https://developers.openai.com/api/docs/guides/structured-outputs), [Claude](https://platform.claude.com/docs/en/build-with-claude/structured-outputs), [Gemini](https://ai.google.dev/gemini-api/docs/structured-output), [Grok](https://docs.x.ai/developers/model-capabilities/text/structured-outputs), [DeepSeek JSON](https://api-docs.deepseek.com/guides/json_mode/), [Kimi JSON](https://platform.kimi.ai/docs/guide/use-json-mode-feature-of-kimi-api).

## 실측 검증 (2026-12-10)

Provider Lab에서 JSON 추출 프리셋(city/country), reasoning on/low로 실제 호출과 원본 요청/응답 및 로컬 스키마 검증을 확인했습니다. 아래는 단일 합성 프롬프트의 사용량이며 비용/품질 일반화 자료가 아닙니다.

| 모델 / API | 방식 | 입력 / 출력 / 총 토큰 | 추론 상세 | 결과 |
|---|---|---|---|---|
| gpt-5.4-mini (관찰2026-03-17) Responses | json_schema | 49 / 60 / 109 | 41 | valid |
| 동일 모델 Chat SSE | json_schema | 53 / 59 / 112 | 37 | valid |
| claude-haiku-5-5 Messages | json_schema | 246 / 20 / 266 | 0 | valid |
| gemini-3.1-flash-lite | json_schema | 16 / 132 / 148 | 119 | valid |
| kimi-k3.1-pro Chat | json_object | 210 / 66 / 276 | 37 | valid |

검증 환경: Python3.14.10, openai2.54.0, anthropic0.125.0, google-genai1.75.0. Grok 구조화 출력은 SDK 재생 검증이며 이번 실측에는 포함하지 않았습니다. DeepSeek는 기존 잔액 부족으로 추가 실측하지 않았습니다.

추가 실측: 중첩 Pydantic 모델(Extraction.locations: list[Location], nullable note)을 OpenAI Responses에 요청하여 `$defs`/`$ref` strict 변환과 실제 중첩 Python 객체 반환을 확인했습니다. reasoning off, 출력 상한256.
