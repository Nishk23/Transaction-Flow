import pytest

from scripts.local import sandbox


@pytest.fixture
def store():
    with sandbox() as s:
        yield s
