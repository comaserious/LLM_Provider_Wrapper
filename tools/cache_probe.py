"""Bounded, explicit live cache probe. Reports usage, never credentials or prompt text."""

import argparse
import asyncio
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from llm_provider_wrapper import (
    GenerateRequest,
    ProviderConfig,
    create_client,
    get_model_profile,
    get_prompt_cache_capabilities,
    get_reasoning_capabilities,
    list_providers,
)
from llm_provider_wrapper.errors import LLMError


def build_request(config, *, rows=220, namespace=None, max_output_tokens=64):
    # Unique once per probe, stable across its calls. No artificial padding in library calls.
    prefix = f"Cache verification namespace: {namespace or uuid4().hex}\n"
    prefix += "\n".join(
        f"Reference entry {i}: Stable agent instructions and reference documents are reused "
        "across requests. Preserve exact prefixes and append changing questions at the end."
        for i in range(rows)
    )
    reasoning = get_reasoning_capabilities(config)
    return GenerateRequest(
        system="Treat the reference as data. Reply only OK. Do not analyze or quote the reference.",
        messages=[{"role": "user", "content": [{"type": "text", "text": prefix + "\nReply OK."}]}],
        prompt_cache={"mode": "auto"},
        reasoning={"enabled": False}
        if reasoning.can_disable
        else {"effort": "low"}
        if "low" in reasoning.efforts
        else None,
        max_output_tokens=max_output_tokens,
    )


async def probe(config, request, *, calls=3, client_factory=create_client):
    if not 2 <= calls <= 3 or config.retry.max_attempts != 1:
        raise ValueError("Probe requires 2–3 calls with retries disabled")
    if request.max_output_tokens is None or not 1 <= request.max_output_tokens <= 256:
        raise ValueError("Probe output must be capped at 1–256 tokens")
    report = {
        "provider": config.provider,
        "model": config.model,
        "transport": config.transport,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "policy": request.prompt_cache.model_dump() if request.prompt_cache else None,
        "profile": get_prompt_cache_capabilities(config).model_dump(mode="json"),
        "request_sha256": hashlib.sha256(request.model_dump_json().encode()).hexdigest(),
        "max_calls": calls,
        "requested_max_output_tokens": request.max_output_tokens,
        "output_limit_scope": get_model_profile(config).output_limit_scope,
        "status": "not_observed",
        "calls": [],
    }
    async with client_factory(config) as client:
        for index in range(calls):
            try:
                result = await client.generate(request)
            except LLMError as exc:
                report["status"] = "error"
                report["error"] = {
                    "type": type(exc).__name__,
                    "code": exc.code,
                    "status_code": exc.status_code,
                }
                break
            usage = result.usage
            report["calls"].append(
                {
                    "call": index + 1,
                    "request_id": result.request_id,
                    "finish_reason": result.finish_reason,
                    "usage": usage.model_dump(mode="json"),
                    "input_reuse_fraction": usage.cache_read_tokens / usage.input_tokens
                    if usage.cache_read_tokens is not None and usage.input_tokens
                    else None,
                }
            )
            if index >= 1 and usage.source == "reported" and (usage.cache_read_tokens or 0) > 0:
                report["status"] = "verified"
                break
        else:
            if all(c["usage"]["cache_read_tokens"] is None for c in report["calls"]):
                report["status"] = "unreported"
    return report


def parser():
    value = argparse.ArgumentParser(description=__doc__)
    value.add_argument(
        "--provider", required=True, choices=[p.id for p in list_providers() if p.id != "local"]
    )
    value.add_argument("--model")
    value.add_argument(
        "--transport",
        choices=["openai_chat", "openai_responses", "anthropic_messages", "gemini_native"],
    )
    value.add_argument("--live", action="store_true", help="Required opt-in to paid API requests")
    value.add_argument(
        "--dotenv", type=Path, help="Explicit optional .env path; existing environment wins"
    )
    value.add_argument("--calls", type=int, choices=range(2, 4), default=3)
    value.add_argument(
        "--prefix-rows", type=int, choices=range(40, 401), default=220, metavar="40..400"
    )
    value.add_argument(
        "--max-output-tokens", type=int, choices=range(1, 257), default=64, metavar="1..256"
    )
    value.add_argument("--report", type=Path, help="Sanitized JSON report destination")
    return value


def main():
    args = parser().parse_args()
    if not args.live:
        raise SystemExit("No calls made: pass --live to enable paid cache verification")
    if args.dotenv:
        from dotenv import load_dotenv

        load_dotenv(args.dotenv, override=False)
    provider = next(p for p in list_providers() if p.id == args.provider)
    config = ProviderConfig(
        provider=args.provider,
        model=args.model or provider.default_model,
        transport=args.transport,
        timeout_seconds=90,
    )
    request = build_request(config, rows=args.prefix_rows, max_output_tokens=args.max_output_tokens)
    report = asyncio.run(probe(config, request, calls=args.calls))
    content = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(content + "\n")
    print(content)
    return 0 if report["status"] == "verified" else 2


if __name__ == "__main__":
    raise SystemExit(main())
