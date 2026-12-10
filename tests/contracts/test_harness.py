from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.helpers.profiles import TestProfile, load_profile
from tests.helpers.replay import ReplayCase


def test_profile_requires_limits_and_no_secrets():
    with pytest.raises(ValidationError):
        TestProfile(id="x", provider="local", model="m", transport="openai_chat", api_key="secret")
    p = load_profile(Path("tests/profiles/fake.yaml"))
    assert p.limits.max_attempts == 3
    assert p.api_key_env is None


def test_fixture_origin_is_explicit():
    with pytest.raises(ValidationError):
        ReplayCase(
            common_request={},
            native_request_expected={},
            native_responses=[],
            common_response_expected={},
            metadata={},
        )


def test_offline_default_blocks_network(socket_disabled):
    import socket

    import pytest_socket

    with (
        pytest.warns(UserWarning, match="socket.socket"),
        pytest.raises(pytest_socket.SocketBlockedError),
    ):
        socket.socket()
