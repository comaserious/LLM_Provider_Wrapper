from pathlib import Path

import pytest

from tests.helpers.probe import run_probe
from tests.helpers.profiles import load_profile


@pytest.mark.live
async def test_cloud_profile(request):
    p = load_profile(Path(request.config.getoption("--profile")))
    r = await run_probe(p, p.scenarios, mode="live")
    assert all(x.status in {"passed", "unsupported"} for x in r.results.values()), (
        r.model_dump_json()
    )


@pytest.mark.local
async def test_local_profile(request):
    p = load_profile(Path(request.config.getoption("--profile")))
    r = await run_probe(p, p.scenarios, mode="local")
    assert all(x.status in {"passed", "unsupported"} for x in r.results.values()), (
        r.model_dump_json()
    )
