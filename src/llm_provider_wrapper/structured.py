"""Native output-format mapping and final local validation; no automatic retry."""

import copy
import json
from typing import Any
from urllib.parse import unquote

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import SchemaError

from .config import ProviderConfig
from .errors import InvalidRequestError, UnsupportedFeatureError
from .models import (
    GenerateRequest,
    GenerateResponse,
    StructuredOutput,
    _finite_float,
    _reject_nonfinite,
)
from .registry import get_model_profile

_CHECKER = FormatChecker()


def _resolve(root, ref):
    if not isinstance(ref, str) or not (ref == "#" or ref.startswith("#/")):
        raise ValueError("Only local JSON Schema references are supported")
    node = root
    if ref != "#":
        try:
            for key in unquote(ref[2:]).split("/"):
                node = node[key.replace("~1", "/").replace("~0", "~")]
        except KeyError, TypeError:
            raise ValueError("Unresolved local JSON Schema reference") from None
    if not isinstance(node, (dict, bool)):
        raise ValueError("Reference must identify a schema")
    return node


def _nodes(schema, root=None, refs=(), depth=0):
    if depth > 100:
        raise ValueError("JSON Schema nesting exceeds supported depth")
    if not isinstance(schema, dict):
        return
    root = schema if root is None else root
    yield schema
    if (
        "$id" in schema
        or "$dynamicRef" in schema
        or "$dynamicAnchor" in schema
        or "$anchor" in schema
    ):
        raise ValueError("Schema identifiers and dynamic/anchor references are not supported")
    if "$ref" in schema:
        ref = schema["$ref"]
        if ref in refs:
            raise ValueError("Recursive JSON Schemas are not supported")
        yield from _nodes(_resolve(root, ref), root, (*refs, ref), depth + 1)
    for key in ("properties", "$defs", "definitions", "patternProperties", "dependentSchemas"):
        for child in schema.get(key, {}).values():
            yield from _nodes(child, root, refs, depth + 1)
    for key in (
        "items",
        "additionalProperties",
        "contains",
        "propertyNames",
        "not",
        "if",
        "then",
        "else",
        "unevaluatedProperties",
        "unevaluatedItems",
    ):
        if key in schema:
            yield from _nodes(schema[key], root, refs, depth + 1)
    for key in ("anyOf", "allOf", "oneOf", "prefixItems"):
        for child in schema.get(key, []):
            yield from _nodes(child, root, refs, depth + 1)


def validate_schema(schema: dict, *, strict: bool = False) -> None:
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError:
        raise ValueError("Invalid Draft 2020-12 JSON Schema") from None
    if "$schema" in schema and schema["$schema"] != "https://json-schema.org/draft/2020-12/schema":
        raise ValueError("Only JSON Schema Draft 2020-12 is supported")
    root = _resolve(schema, schema["$ref"]) if "$ref" in schema else schema
    if not isinstance(root, dict) or root.get("type") != "object":
        raise ValueError("Output schema root must be an object")
    for node in _nodes(schema):
        if "format" in node and node["format"] not in _CHECKER.checkers:
            raise ValueError("This JSON Schema format has no installed local validator")
        if strict and (node.get("type") == "object" or "properties" in node):
            if node.get("additionalProperties") is not False:
                raise ValueError("Native schema objects require additionalProperties=false")
            if set(node.get("required", [])) != set(node.get("properties", {})):
                raise ValueError("Native schema objects require every property in required")


def strict_schema(schema: dict) -> dict:
    result = copy.deepcopy(schema)
    # Validate references and recursion before transforming the copy.
    validate_schema(result)
    for node in _nodes(result):
        node.pop("default", None)
        if node.get("type") == "object" or "properties" in node:
            if node.get("additionalProperties", False) is not False:
                raise ValueError("Native strict output cannot represent arbitrary object keys")
            node["additionalProperties"] = False
            node["required"] = list(node.get("properties", {}))
    validate_schema(result, strict=True)
    return result


def map_output_format(request: GenerateRequest, config: ProviderConfig) -> dict[str, Any]:
    fmt = request.output_format
    if fmt is None:
        return {}
    native = request.provider_options
    output_config = native.get("output_config")
    if (
        {
            "text",
            "response_format",
            "response_mime_type",
            "response_json_schema",
            "response_schema",
            "responseMimeType",
            "responseJsonSchema",
            "responseSchema",
        }
        & native.keys()
    ) or (isinstance(output_config, dict) and "format" in output_config):
        raise InvalidRequestError("Common output_format conflicts with native output settings")
    profile = get_model_profile(config)
    if fmt.type not in profile.output_modes:
        raise UnsupportedFeatureError(
            "Output mode is not verified for this model/transport", code="output_format_unsupported"
        )
    if request.tools and not profile.output_with_tools:
        raise UnsupportedFeatureError(
            "Output mode combined with tools is not verified for this model",
            code="output_tools_unsupported",
        )
    schema = copy.deepcopy(fmt.json_schema)
    if config.transport == "openai_responses":
        value: dict[str, Any] = {"type": fmt.type}
        if fmt.type == "json_schema":
            value.update(name=fmt.name, schema=schema, strict=True)
        return {"text": {"format": value}}
    if config.transport == "openai_chat":
        value = {"type": fmt.type}
        if fmt.type == "json_schema":
            value["json_schema"] = {"name": fmt.name, "schema": schema, "strict": True}
        return {"response_format": value}
    if config.transport == "anthropic_messages":
        return {"output_config": {"format": {"type": "json_schema", "schema": schema}}}
    result: dict[str, Any] = {"response_mime_type": "application/json"}
    if fmt.type == "json_schema":
        result["response_json_schema"] = schema
    return result


def output_system(request: GenerateRequest) -> str | None:
    if request.output_format is None or request.output_format.type != "json_object":
        return request.system
    instruction = "Return only a JSON object that matches this JSON Schema:\n" + json.dumps(
        request.output_format.json_schema, ensure_ascii=False, separators=(",", ":")
    )
    return ((request.system + "\n\n") if request.system else "") + instruction


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def validate_output(response: GenerateResponse, request: GenerateRequest) -> GenerateResponse:
    if request.output_format is None:
        return response
    if response.finish_reason == "blocked":
        outcome = StructuredOutput(status="refused")
    elif response.finish_reason not in {"stop", "tool_call"}:
        outcome = StructuredOutput(status="incomplete")
    elif response.tool_calls:
        outcome = StructuredOutput(status="tool_call")
    else:
        try:
            value = json.loads(
                response.text,
                object_pairs_hook=_unique_object,
                parse_constant=_reject_nonfinite,
                parse_float=_finite_float,
            )
            validator = Draft202012Validator(
                request.output_format.json_schema, format_checker=_CHECKER
            )
            errors = []
            for error in validator.iter_errors(value):
                path = "/".join(str(p) for p in error.absolute_path)
                errors.append(f"/{path}: {error.validator}")
                if len(errors) >= 10:
                    break
            outcome = (
                StructuredOutput(status="invalid", errors=tuple(errors))
                if errors
                else StructuredOutput(status="valid", data=value)
            )
        except ValueError, TypeError, RecursionError:
            outcome = StructuredOutput(status="invalid", errors=("invalid_json",))
    return response.model_copy(update={"structured_output": outcome})
