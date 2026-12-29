import shutil

import pytest

from app import data


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    """One finished market database, copied for each test because building it is slow."""
    path = tmp_path_factory.mktemp("built") / "app.db"
    data.build(path)
    return path


@pytest.fixture
def fresh_db(built, tmp_path, monkeypatch):
    monkeypatch.setattr(data, "DB_PATH", tmp_path / "t.db")
    shutil.copy(built, data.DB_PATH)
