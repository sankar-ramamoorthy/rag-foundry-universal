from pathlib import Path

import pytest
from screening_samples import FILES, write


@pytest.fixture
def planted(tmp_path) -> Path:
    return write(tmp_path / "source", FILES)
