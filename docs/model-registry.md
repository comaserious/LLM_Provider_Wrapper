# 통합 모델 프로필

패키지의 `src/llm_provider_wrapper/registry.json`이 모델 메타데이터의 원본입니다. ProviderConfig 기본값, 키 환경변수, Playground 목록과 지원 정보, 샘플링 검증, reasoning 및 출력 형식이 이 레지스트리를 사용합니다. 공급사 요청 변환 알고리즘은 어댑터에 남습니다.

## 조회

```python
from llm_provider_wrapper import ProviderConfig, get_model_profile, list_model_profiles, list_providers

config = ProviderConfig(provider="openai", model="gpt-5.4-mini")
profile = get_model_profile(config)
print(profile.reasoning.efforts)
print(profile.output_modes)
print(profile.features)
print(profile.evidence, profile.validation)
```

조회는 네트워크/SDK를 사용하지 않습니다. 결과는 독립된 복사본이므로 수정해도 전체 레지스트리가 바뀌지 않습니다. `get_reasoning_capabilities`와 기존 config.DEFAULTS/factory.KEY_ENV는 같은 데이터를 사용하는 호환 API입니다. Playground `/api/profile/{provider}?model=...&transport=...`도 동일한 내용을 제공합니다. 기존 `/api/reasoning`은 유지합니다.

## 등록 내용

- providers: 이름, 기본 URL/transport/model, 사용 가능한 transport, 키 환경변수 우선순위, 허용 native 옵션과 샘플링 제한 규칙, 재사용할 validation_profile(generic/openai/deepseek/kimi).
- transports: 공통 옵션과 허용 native 옵션.
- models: 정확한 alias, 허용 snapshot 형태, transport, tools/usage 등 기능, reasoning 전략·on/off·강도·예산, output_modes, 도구와 출력 형식 조합, 문서 근거와 검증 수준.

validation은 documented/replay/live/custom/unknown을 구분합니다. 기능 지원 선언이 실제 테스트 통과를 뜻하지 않습니다. 현재 이관한 내장 프로필은 문서 기반으로 표시합니다. 특정 모델의 실제 검증 내역은 별도 보고서를 확인하세요.

alias/snapshot 규칙에 맞지 않거나 transport가 다른 모델은 unknown입니다. 로컬 서버도 OpenAI 호환이라는 이유만으로 기능을 지원한다고 표시하지 않습니다. 명시적 ProviderConfig.capabilities 선언은 기존처럼 기능 검사에 적용되지만, 이것만으로 미등록 모델의 reasoning/출력 변환 정책을 만들지는 않습니다.

## 새 모델 추가

1. [분석 템플릿](providers/_template.md)에 공식 규격과 native 요청/응답, 서버/SDK 버전, 검증 범위를 기록합니다.
2. registry.json에 모델 프로필을 추가합니다. 기존 wire 전략을 재사용하면 어댑터 코드를 바꾸지 않아도 됩니다.
3. SDK HTTP 재생으로 옵션·스키마·도구·스트림·오류·토큰 매핑을 검증합니다. 새 프로토콜이면 어댑터 변환도 구현합니다.
4. 명시적인 소량 실제 호출을 별도로 실행합니다. 결과를 documented/replay/live 상태와 혼동하지 않습니다.

Provider 추가 시 providers 데이터에 기본 endpoint/auth/transport를 등록합니다. 기존 transport를 재사용하는 경우 화면과 설정 목록은 이 데이터에서 생성됩니다. 지원하지 않는 인증/프로토콜/옵션 정책은 구현이 추가로 필요합니다.

## 외부 에이전트 프로젝트에서 로컬 모델 등록

자신이 검증한 서버/모델은 앱 시작 시 명시적으로 등록할 수 있습니다.

```python
from llm_provider_wrapper import ModelProfile, register_model_profile

register_model_profile(ModelProfile(
    id="our-local-model-v1",
    provider="local",
    models=("our-installed-model",),
    transports=("openai_chat",),
    features={"stream": "supported", "tools": "supported", "usage": "supported"},
    output_modes=("json_schema",),  # 실제 서버/모델 조합에서 확인한 경우에만
    output_with_tools=True,
    validation="custom",
    evidence=("our offline and local integration tests",),
))
```

등록은 프로세스 내부에 적용됩니다. FastAPI는 lifespan/모듈 초기화 등 클라이언트 생성 전에 등록하고, 여러 워커에는 각각 적용하세요. 중복 ID와 겹치는 alias는 거부하며 기존 프로필을 덮어쓰지 않습니다. 입력 객체는 복사 후 검증하므로 나중에 수정해도 등록 내용이 변하지 않습니다. reasoning 제어를 추가할 때는 reasoning_wire, ReasoningCapabilities, 지원 transport가 일치해야 합니다. 지원 강도 방식에는 on_effort, 예산 방식에는 유효 범위가 필요합니다.

공개 등록 API는 기능을 자동 발견하거나 실제로 검증하지 않습니다. 사용자 지정 프로필을 Playground에서도 쓰려면 해당 프로세스 시작 시 등록해야 합니다.
