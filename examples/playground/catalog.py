import os
import time

import httpx

from llm_provider_wrapper.config import DEFAULTS, ProviderConfig
from llm_provider_wrapper.registry import get_provider_definition, list_providers

PROVIDERS = {
    p.id: {"name": p.name, "model": p.default_model, "transports": list(p.transports)}
    for p in list_providers()
}


def api_key(provider):
    definition = get_provider_definition(provider)
    return (
        next((os.environ[key] for key in definition.key_envs if os.getenv(key)), None)
        if definition
        else None
    )


def base_url(provider):
    return (
        os.getenv("LOCAL_BASE_URL", "http://localhost:11434/v1")
        if provider == "local"
        else DEFAULTS[provider][1]
    )


def provider_catalog():
    return [
        {
            "id": p,
            **info,
            "configured": bool(api_key(p)) or p == "local",
            "default_model": os.getenv("LOCAL_MODEL", "") if p == "local" else info["model"],
        }
        for p, info in PROVIDERS.items()
    ]


class Catalog:
    def __init__(self, transport=None):
        self.transport = transport
        self.cache = {}

    async def models(self, provider, *, refresh=False):
        cached = self.cache.get(provider)
        if not refresh and cached and time.monotonic() - cached[0] < 300:
            return {**cached[1], "cached": True}
        key = api_key(provider)
        if not key and provider != "local":
            return {
                "models": [],
                "status": "unconfigured",
                "cached": False,
                "message": "서버에 API 키가 설정되지 않았습니다.",
            }
        url = base_url(provider).rstrip("/") + "/models"
        headers = {"authorization": "Bearer " + (key or "local")}
        if provider == "anthropic":
            headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
            url = base_url(provider) + "/v1/models"
        if provider == "gemini":
            headers = {"x-goog-api-key": key}
            url = base_url(provider) + "/v1beta/models?pageSize=1000"
        try:
            # Apply the same endpoint validation used for generation before any network call.
            ProviderConfig(provider=provider, model="catalog", base_url=base_url(provider))
            async with httpx.AsyncClient(transport=self.transport, timeout=20) as http:
                response = await http.get(url, headers=headers)
            if response.status_code != 200:
                return {
                    "models": [],
                    "status": "error",
                    "http_status": response.status_code,
                    "cached": False,
                    "message": "모델 목록을 조회하지 못했습니다. 모델 ID를 직접 입력할 수 있습니다.",
                }
            body = response.json()
            field = "models" if provider == "gemini" else "data"
            if not isinstance(body, dict) or not isinstance(body.get(field), list):
                raise ValueError("Unexpected model catalog")
            models = []
            for item in body[field]:
                if not isinstance(item, dict):
                    raise ValueError("Unexpected model entry")
                name = item.get("name") if provider == "gemini" else item.get("id")
                if isinstance(name, str):
                    models.append(name.removeprefix("models/") if provider == "gemini" else name)
            models = list(dict.fromkeys(m for m in models if isinstance(m, str) and m))
            default = PROVIDERS[provider]["model"]
            models.sort(key=lambda x: (x != default, x))
            result = {
                "models": models,
                "status": "ready",
                "cached": False,
                "truncated": bool(body.get("nextPageToken") or body.get("has_more")),
            }
            self.cache[provider] = (time.monotonic(), result)
            return result
        except httpx.HTTPError, ValueError, TypeError:
            return {
                "models": [],
                "status": "error",
                "cached": False,
                "message": "모델 서버에 연결하지 못했습니다. 모델 ID를 직접 입력할 수 있습니다.",
            }
