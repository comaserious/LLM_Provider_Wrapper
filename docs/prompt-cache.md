# 공통 자동 입력 캐시

```python
from llm_provider_wrapper import GenerateRequest, PromptCacheConfig

request = GenerateRequest(
    system="반복해서 사용하는 고정 지시문...",
    messages=[{"role": "user", "content": [{"type": "text", "text": "질문"}]}],
    prompt_cache=PromptCacheConfig(mode="auto"),
    max_output_tokens=256,
)
response = await client.generate(request)
print(response.usage.cache_read_tokens, response.usage.cache_write_tokens)
```

기존 요청과 `mode="provider_default"`는 제공자 기본 동작을 유지합니다. `auto`는 **추가 네트워크 호출 없이** 모델별 자동 캐시 정책을 적용합니다. 기본 캐시가 켜진 제공자에서 provider_default는 캐시 끄기가 아닙니다. 공통 off는 제공하지 않습니다. 입력을 늘리거나 순서를 바꾸거나 임의의 캐시 키를 생성하지 않습니다.

| 제공자/프로필 | auto가 만드는 실제 요청 | 선택 옵션 |
|---|---|---|
| Anthropic Messages | 최상위 `cache_control={"type":"ephemeral"}` | `ttl_seconds=300` → 5m, `3600` → 1h |
| OpenAI Chat / Responses (등록된 기존 모델) | 자동 캐시 유지 | `key` → prompt_cache_key; 일부 모델만 `86400` → prompt_cache_retention=24h |
| Grok Chat / Responses | 자동 캐시 유지 | `key` → prompt_cache_key |
| DeepSeek | 기본 자동 캐시 유지 | 없음 |
| Kimi K3.1 | `prompt_cache_options={"mode":"implicit"}` | `ttl_seconds=300` → 5m, `3600` → 1h |
| Gemini GenerateContent | 기본 implicit 캐시 유지 | 없음 |
| 미등록 모델 / 로컬 / Kimi K2.5 | 지원 미확인 | auto는 HTTP 전 오류 |

모든 옵션은 해당 모델 프로필 기준입니다. `get_prompt_cache_capabilities(config)` 또는 `/api/profile/{provider}`의 `prompt_cache`로 확인합니다. OpenAI의 24h는 현재 레지스트리에서 GPT-5.4/5.2/5.1/5에만 허용합니다. Mini/nano에는 추측해서 적용하지 않습니다. `in_memory`는 고정 초 단위 TTL로 대응할 수 없어 공통 ttl_seconds로 노출하지 않습니다. 새 모델 세대의 다른 캐시 API는 모델 분석과 전략 추가가 필요합니다.

`ttl_seconds`와 `key`는 auto에서만 허용합니다. 지원하지 않는 값과 공통/네이티브 캐시 옵션 중복은 HTTP 전에 오류로 반환합니다. 공통 정책을 생략하거나 provider_default로 쓰면 명시적으로 허용한 provider_options 탈출구는 유지됩니다. `key`는 안정된 라우팅 힌트이며 캐시 생성·적중·사용자 간 접근 격리를 보장하지 않습니다.

TTL은 제공자의 유지 정책으로 매핑되며 정확한 삭제 시각이나 적중 보장이 아닙니다. Kimi는 최초 쓰기 시 TTL이 고정되고, 적중하면 그 TTL로 갱신합니다. 긴 TTL은 쓰기 비용이 늘 수 있습니다. Gemini의 explicit cache 생성·참조·삭제/보관료는 별도 생명주기이므로 이번 정책에서 제외했습니다.

고정된 지시문·도구 정의·참조 문서를 앞에 놓고 질문·작업 상태는 뒤에 추가하세요. 접두부의 문자열, 메시지 순서, 도구, 스키마, 추론 설정 변경은 적중에 영향을 줍니다. `min_prefix_tokens=null`은 최소 길이가 요청에 따라 달라지거나 문서에 공개되지 않았다는 뜻입니다. 앱에서 캐시를 위해 무조건 입력을 늘리지 말고 실제 반복 비용을 비교하세요.

## 결과 읽기

`cache_read_tokens > 0`인 응답만 실제 읽기 적중입니다. 0은 보고된 미적중, null은 미제공입니다. 쓰기 토큰도 null과 0을 구분합니다. Anthropic 공통 input_tokens에는 일반 입력+캐시 읽기+쓰기가 포함되며 이들을 다시 더하지 않습니다. 스트림에서도 최종 usage를 기준으로 판단합니다.

화면의 **입력 토큰 재사용률**은 `cache_read_tokens / input_tokens`이며 요청별 적중률이나 할인율이 아닙니다. 입력이 0이거나 필요한 값이 없으면 미제공입니다. 공급자별 쓰기·저장 비용이 달라 토큰 비율을 금액 절감으로 환산하지 않습니다.

Provider Lab에서 `캐시 반복 테스트` 프리셋을 선택하고 같은 모델·입력으로 실행을 반복하면 실제 요청과 원본 usage, 공통 usage를 네 단계 화면에서 비교할 수 있습니다. 프리셋은 긴 입력의 비용이 발생하며, 실행 버튼을 누를 때만 호출됩니다. 기본 요청에서는 Provider 기본값이 선택됩니다.

## 명시적인 실제 테스트

```sh
.venv/bin/python -m tools.cache_probe --provider anthropic --live --dotenv .env \
  --calls 3 --max-output-tokens 64 --report reports/cache/anthropic.json
.venv/bin/python -m tools.cache_probe --provider openai --transport openai_chat \
  --live --dotenv .env --report reports/cache/openai-chat.json
```

실행당 최대 2–3회, 출력 요청값은 1–256 토큰, 재시도는 꺼져 있습니다. `--live` 없이는 호출하지 않습니다. 최초 응답에서 읽기 토큰이 있어도 최소 두 번 동일 요청으로 검증합니다. 두 번째 이후 실제 읽기가 확인되면 종료합니다. 고유한 테스트 접두부는 실행 내에서 유지됩니다. 보고서에는 요청 해시와 usage만 저장하고 프롬프트·키는 저장하지 않습니다. 적중 미관측/미제공/오류는 종료 코드 2입니다.

**Grok의 max_output_tokens는 표시 답변만 제한하며 추론·도구 토큰은 포함하지 않습니다.** 요청한 64보다 전체 output_tokens가 클 수 있습니다. 프로필의 `output_limit_scope="visible_output"`과 보고서의 실제 reasoning_tokens/output_tokens를 함께 확인하세요. 다른 모델의 미확인 범위는 unknown이며 총 과금 상한을 보장하지 않습니다. ([Grok 출력 한도](https://docs.grok.com/developers/model-capabilities/text/best-practices))

실측 결과는 [캐시 검증 기록](cache-verification-2026-12-10.md)을 참조하세요. 오프라인 fixture 테스트는 변환·usage 검증이며 실제 적중 증거와 구분합니다.

공식 근거: [Anthropic](https://platform.claude.com/docs/en/build-with-claude/prompt-caching), [OpenAI](https://developers.openai.com/api/docs/guides/prompt-caching), [Grok](https://docs.grok.com/developers/advanced-api-usage/prompt-caching), [DeepSeek](https://api-docs.deepseek.com/guides/kv_cache/), [Kimi](https://platform.kimi.ai/docs/guide/context-caching), [Gemini](https://aistudio.google.com/docs/caching). 프로필별 확인일과 근거도 레지스트리에 포함됩니다.
