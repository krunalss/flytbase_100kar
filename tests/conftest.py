"""The simulated patrol, watched once and shared by the tests that only read from it."""

import pytest

from drone_agent.patrols import PATROLS
from drone_agent.store import Store


@pytest.fixture(scope="session")
def patrol_store():
    store = Store()
    for _ in PATROLS["simulated"].watch(store):
        pass
    return store
