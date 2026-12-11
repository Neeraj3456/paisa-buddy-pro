import os
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())  # keep tests off real data
os.environ["ENABLE_WEB_SEARCH"] = "0"

import pytest

from pipeline.store import ExpenseStore


@pytest.fixture
def store(tmp_path):
    return ExpenseStore(tmp_path / "t.db")
