"""The simulated patrol, watched once and shared by the tests that only read from it."""

import pytest

from drone_agent.patrols import PATROLS


@pytest.fixture(scope="session")
def patrol_store():
    return PATROLS["simulated"].index()
