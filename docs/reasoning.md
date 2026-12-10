# 공통 Reasoning 설정

에이전트와 Provider Lab은 동일한 `GenerateRequest.reasoning` 계약을 사용합니다. `generate()`와 `stream()` 모두 적용됩니다.

```python
from llm_provider_wrapper import (
    GenerateRequest, ProviderConfig, ReasoningConfig, create_client,
    get_reasoning_capabilities,
)

config = ProviderConfig(provider="openai", model="gpt-5.4-mini")
support = get_reasoning_capabilities(config)  # SDK/네트워크 호출 없음
print(support.can_disable, support.efforts)
request = GenerateRequest(
    messages=[{"role": "user", "content": [{"type": "text", "text": "계획을 세워줘"}]}],
    reasoning=ReasoningConfig(enabled=True, effort="low"),
    max_output_tokens=2048,
)
# async with create_client(config) as client:
#     response = await client.generate(request)
```

- 생략 또는 `reasoning=None`: 기존 공급사 기본 동작/native 옵션을 유지합니다. 기본값이 off라는 뜻은 아닙니다.
- `ReasoningConfig(enabled=True)`: 프로필의 on 설정을 사용합니다. OpenAI GPT-5.4는 기본 API 동작이 none이므로 명시적 on에서는 medium을 전송합니다. `on_effort`로 이 값을 확인할 수 있습니다.
- `ReasoningConfig(enabled=False)`: 실제 off를 요청합니다. off가 불가능한 모델은 `UnsupportedFeatureError(code="reasoning_off_unsupported")`입니다.
- `ReasoningConfig(effort="high")`: on과 지원 강도를 지정합니다. 이름은 minimal/low/medium/high/xhigh/max이며 모델이 지원하는 부분집합만 허용합니다. 임의 강도 변환이나 클램핑을 하지 않습니다.
- `ReasoningConfig(budget_tokens=2048)`: 예산 방식 모델에서 사용합니다. effort와 budget_tokens는 함께 사용할 수 없습니다. off에도 두 필드를 지정할 수 없습니다.

강도 이름은 공급사 사이의 동일한 계산량이나 비용을 뜻하지 않습니다. `minimal`은 off와 다릅니다. 높은 강도는 더 많은 추론 토큰을 사용할 수 있고, 요청이 단순하면 on이어도 추론 토큰이 0일 수 있습니다. 예산의 강제성도 공급사마다 다릅니다. Gemini thinking_budget은 soft limit입니다. `max_output_tokens`에는 추론과 최종 출력이 함께 포함되므로 너무 작으면 최종 텍스트 없이 종료될 수 있습니다. `usage.reasoning_tokens`는 상세값이며 `output_tokens`/`total_tokens`에 다시 더하지 마세요.

## 현재 등록 범위

공식 문서 확인일: **2026-12-10**. 아래 표는 문서 기반 지원 정보이고 모든 모델의 실제 호출 검증을 뜻하지 않습니다. 정확한 표기만 등록하며 OpenAI 날짜 snapshot(`-YYYY-MM-DD`)과 Claude 날짜 snapshot(`-YYYYMMDD`)을 동일 프로필로 처리합니다. 표에 없는 모델/로컬 서버는 지원 미확인(`status="unknown"`)이고 명시적인 공통 제어를 전송 전에 거부합니다. reasoning 생략 시 기존 호출은 가능합니다.

| Provider / 모델 | Off | On 강도 또는 예산 | 실제 매핑 |
|---|---|---|---|
| OpenAI gpt-5.4 / gpt-5.4-mini / gpt-5.4-nano / gpt-5.2 | 가능 | low, medium(기본), high, xhigh | Responses `reasoning.effort`, Chat `reasoning_effort`; off=none |
| OpenAI gpt-5.1 | 가능 | low, medium(기본), high | 동일 |
| OpenAI gpt-5 / gpt-5-mini / gpt-5-nano | 불가 | minimal, low, medium(기본), high | 동일; minimal로 off를 흉내 내지 않음 |
| OpenAI o1 / o3 / o3-mini / o4-mini | 불가 | low, medium(기본), high | 동일 |
| Grok grok-4.7 / grok-4.6 | 불가 | low, medium, high(기본), xhigh | Responses `reasoning.effort`, Chat `reasoning_effort` |
| Grok grok-4.5 | 불가 | low, medium, high(기본) | 동일 |
| Grok grok-4.3 | 가능 | low(기본), medium | 동일; off=none |
| DeepSeek deepseek-flash / deepseek-v4-pro | 가능 | low, high(기본), max | `thinking.type` 및 `reasoning_effort` |
| Kimi kimi-k3.1-pro / kimi-k3.1-pro-highspeed | 불가 | low, high, max(기본) | `reasoning_effort`; thinking 필드를 보내지 않음 |
| Kimi kimi-k2.5 | 가능 | on/off만 | `thinking.type` |
| Claude claude-haiku-5-5 | 가능 | low, medium(기본), high, xhigh, max | on: `thinking.type=adaptive`, `output_config.effort`; off: disabled |
| Claude claude-opus-4-6 / claude-sonnet-4-6 | 가능 | low, medium, high(기본), max | 동일 |
| Claude claude-opus-5-5 / claude-sonnet-5-5 | 불가 | low, medium(기본), high, xhigh, max | adaptive + effort |
| Claude claude-haiku-4-5 / claude-sonnet-4-5 / claude-opus-4-5 | 가능 | budget_tokens ≥1024(기본1024), 출력한도보다 작게 | `thinking.type=enabled`, `thinking.budget_tokens`; off: disabled |
| Gemini gemini-3.1-flash-lite / gemini-3.1-flash-lite-preview / gemini-3-flash-preview | 불가 | minimal, low, medium, high(on 기본) | `thinking_config.thinking_level` |
| Gemini gemini-3.1-pro-preview | 불가 | low, medium, high(기본) | 동일 |
| Gemini gemini-3-pro-preview | 불가 | low, high(기본) | 동일 |
| Gemini gemini-2.5-flash | 가능 | 예산1–24576; 미지정 시 adaptive(-1) | `thinking_config.thinking_budget`; off=0 |
| Gemini gemini-2.5-flash-lite | 가능 | 예산512–24576; 미지정 시 adaptive(-1) | 동일 |
| Gemini gemini-2.5-pro | 불가 | 예산128–32768; 미지정 시 adaptive(-1) | 동일 |

Claude Opus4.5는 native effort도 제공하지만 공통 인터페이스에서는 예산 제어만 제공합니다. Sonnet5.5의 between_tools는 도구 사이 thinking이 남으므로 완전한 off로 매핑하지 않습니다. 구 Claude budget thinking과 required/named tool_choice의 조합은 거부합니다. 설치된 Anthropic SDK의 API 버전은 2023-06-01이며, 구 Claude에서 thinking on일 때 temperature 변경과 top_p<0.95를 전송 전에 거부합니다. off에서는 기존 샘플링을 유지합니다. Grok4.3은 모델 페이지와 reasoning 가이드의 강도 목록이 달라, 현재는 reasoning 가이드에 명시된 low/medium만 등록했습니다. DeepSeek는 공통 reasoning을 변환한 상태로 샘플링 지원을 판정합니다.

## Native 옵션 및 모델 추가

공통 reasoning과 native `reasoning`/`reasoning_effort`/`thinking`/`thinking_config` 또는 `output_config.effort`를 동시에 지정하면 `InvalidRequestError`입니다. 두 설정이 같아도 어느 쪽을 적용할지 추측하지 않습니다. `output_config.format` 등 다른 필드는 병합하여 보존합니다. 공통 reasoning을 생략한 native 옵션 경로는 기존 동작을 유지합니다.

새 모델은 [분석 템플릿](providers/_template.md)에 공식 근거, 모델/서버 버전, on/off 의미, 정확한 강도와 예산 범위, 실제 native 요청, 토큰 집계를 기록하세요. `src/llm_provider_wrapper/registry.json`에 명시적 모델 정책을 추가하고 `tests/replay/test_reasoning.py`에 기대 HTTP 필드 및 미지원 설정의 사전 거부 테스트를 추가합니다. 실제 호출은 별도로 검증합니다. OpenAI 호환 서버라는 이유만으로 reasoning_effort가 정확히 적용된다고 가정하지 않습니다. 예를 들어 Ollama GPT-OSS는 none을 low로 변환하므로 off라고 표시할 수 없습니다.

## 근거

- OpenAI: [GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini), [GPT-5.4 가이드](https://developers.openai.com/api/docs/guides/latest-model?model=gpt-5.4), [Reasoning 가이드](https://developers.openai.com/api/docs/guides/reasoning).
- Anthropic: [Thinking 규격](https://platform.claude.com/docs/en/build-with-claude/thinking), [Effort](https://platform.claude.com/docs/en/build-with-claude/effort), [구 Extended thinking](https://platform.claude.com/docs/en/build-with-claude/extended-thinking).
- Gemini: [Thinking level](https://ai.google.dev/gemini-api/docs/thinking), [토큰 예산과 off](https://docs.cloud.google.com/gemini/platform/models/capabilities/thinking), [GenerateContent API](https://ai.google.dev/api/generate-content#thinkingconfig).
- [Grok reasoning](https://docs.x.ai/developers/model-capabilities/text/reasoning), [DeepSeek thinking](https://api-docs.deepseek.com/guides/thinking_mode/), [Kimi effort](https://platform.kimi.ai/docs/guide/use-reasoning-effort), [Ollama 호환성 제약](https://docs.ollama.com/api/openai-compatibility).

## 실제 검증

2026-12-10, Python3.14.10 / OpenAI SDK2.54.0 / google-genai1.75.0. 모델은 gpt-5.4-mini(관찰 snapshot2026-03-17), gemini-3.1-flash-lite. 프롬프트는 합성 `Reply exactly OK.`입니다.

| 호출 | 요청 reasoning | 입력 / 출력 / 총량 | 추론 상세 |
|---|---|---|---|
| OpenAI Responses JSON | on / low | 10 / 15 / 25 | 8 |
| OpenAI Responses JSON | off | 10 / 5 / 15 | 0 |
| OpenAI Chat JSON | off | 10 / 4 / 14 | 0 |
| OpenAI Chat SSE | on / low | 10 / 15 / 25 | 5 |
| Gemini GenerateContent JSON | on / low | 5 / 138 / 143 | 137 |

SDK HTTP 요청과 원본/공통 usage를 확인했습니다. Gemini SDK는 generationConfig.thinkingConfig 안에 snake_case 필드를 직렬화하며 실제 API가 수용하는 것을 확인했습니다. 다른 모델의 on/off/강도는 오프라인 SDK HTTP 테스트와 문서 기반이며 이 표의 실측을 확대 적용하지 않습니다. DeepSeek 실제 생성은 기존 잔액 부족으로 추가 호출하지 않았습니다.
