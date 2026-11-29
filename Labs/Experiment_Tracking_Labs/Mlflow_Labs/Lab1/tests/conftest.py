import sys
from pathlib import Path

import mlflow
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


@pytest.fixture
def tracking(tmp_path, monkeypatch):
    """Point MLflow at a throwaway SQLite store so tests never touch the real mlflow.db."""
    monkeypatch.chdir(tmp_path)
    uri = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    mlflow.set_tracking_uri(uri)
    mlflow.set_registry_uri(uri)
    yield uri
    mlflow.set_tracking_uri(None)
