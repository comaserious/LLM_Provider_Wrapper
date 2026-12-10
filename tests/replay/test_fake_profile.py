from tests.helpers.fake_adapter import FakeAdapter, reply
from tests.helpers.replay import load_case


async def test_common_input_is_checked_independently():
    case = load_case("fake", "text")
    adapter = FakeAdapter([reply("hello")])
    response = await adapter.generate(case.common_request)
    assert response.text == case.common_response_expected["text"]
    assert adapter.requests[0].messages[0].content[0].text == "hello"
    assert case.native_request_expected["messages"][0]["role"] == "user"
