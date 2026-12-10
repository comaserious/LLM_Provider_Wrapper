import os

import pytest
import pytest_socket


def pytest_sessionstart(session):
    # urllib3 probes a local IPv6 bind at import time (not a network request).
    # Import before per-test socket guards so that SDK import doesn't mask the probe.
    try:
        import requests  # noqa: F401
    except ImportError:
        pass


def pytest_addoption(parser):
    parser.addoption("--run-live", action="store_true", default=False)
    parser.addoption("--run-local", action="store_true", default=False)
    parser.addoption("--profile", default=None)


def pytest_collection_modifyitems(config, items):
    for item in items:
        if "/contracts/" in str(item.path):
            item.add_marker(pytest.mark.contract)
        if "/replay/" in str(item.path):
            item.add_marker(pytest.mark.replay)
        for marker, flag in (("live", "--run-live"), ("local", "--run-local")):
            if item.get_closest_marker(marker) and not config.getoption(flag):
                item.add_marker(pytest.mark.skip(reason=f"not_run: requires {flag}"))
    if config.getoption("--run-live") or config.getoption("--run-local"):
        path = config.getoption("--profile")
        if not path:
            raise pytest.UsageError("not_run: explicit --profile required")
        from pathlib import Path

        from tests.helpers.profiles import load_profile

        profile = load_profile(Path(path))
        if config.getoption("--run-live") and (
            not profile.api_key_env or not os.getenv(profile.api_key_env)
        ):
            raise pytest.UsageError("not_run: required API key is unavailable")


@pytest.fixture(autouse=True)
def offline_by_default(request):
    allowed = (
        request.node.get_closest_marker("live") and request.config.getoption("--run-live")
    ) or (request.node.get_closest_marker("local") and request.config.getoption("--run-local"))
    if not allowed:
        pytest_socket.disable_socket(allow_unix_socket=True)
    yield
    pytest_socket.enable_socket()
