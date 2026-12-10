import os
import subprocess
import sys
from pathlib import Path

import pytest


def test_public_api_is_available():
    from llm_provider_wrapper import Capabilities, LLMClient, create_client

    assert callable(create_client) and LLMClient and Capabilities


@pytest.mark.packaging
def test_base_wheel_imports_without_optional_sdks(tmp_path):
    wheels = list(Path("dist").glob("*.whl"))
    assert len(wheels) == 1, "Build the wheel before the packaging suite"
    env = tmp_path / "base"
    subprocess.run(
        [sys.executable, "-m", "venv", "--without-pip", str(env)], check=True, capture_output=True
    )
    # Seed only the locked base dependency distributions, never optional SDKs.
    import importlib.metadata
    import shutil

    site = next((env / "lib").glob("python*/site-packages"))
    for package in (
        "pydantic",
        "pydantic-core",
        "annotated-types",
        "typing-extensions",
        "typing-inspection",
        "attrs",
        "jsonschema",
        "jsonschema-specifications",
        "referencing",
        "rpds-py",
    ):
        distribution = importlib.metadata.distribution(package)
        for entry in distribution.files or []:
            if ".." in entry.parts or "__pycache__" in entry.parts:
                continue
            source = Path(distribution.locate_file(entry))
            if source.is_file():
                destination = site / str(entry)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
    result = subprocess.run(
        [
            str(Path(".venv/bin/uv").resolve()),
            "pip",
            "install",
            "--offline",
            "--no-deps",
            "--cache-dir",
            str(Path(".cache/uv").resolve()),
            "--python",
            str(env / "bin/python"),
            str(wheels[0].resolve()),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    code = """
import sys
import llm_provider_wrapper as w
assert not any(n in sys.modules for n in ('openai','anthropic','google.genai','fastapi'))
assert w.get_model_profile(w.ProviderConfig(provider='openai',model='gpt-5.4-mini')).output_modes
fmt = w.OutputFormat(json_schema={'type':'object','properties':{'ok':{'type':'boolean'}},'required':['ok'],'additionalProperties':False})
assert fmt.name == 'response'
from llm_provider_wrapper.errors import MissingDependencyError
try:
    w.create_client(w.ProviderConfig(provider='local',model='m',base_url='http://localhost/v1'))
except MissingDependencyError as e:
    assert '[openai]' in str(e)
else:
    raise AssertionError('optional SDK unexpectedly available')
"""
    subprocess.run(
        [str(env / "bin/python"), "-I", "-c", code],
        check=True,
        capture_output=True,
        env={**os.environ, "PYTHONPATH": ""},
    )
