import hashlib
import numpy as np
import pytest
from fastapi.testclient import TestClient
from relay.config import Settings, DomainError
from relay.engine import FaceSample
from relay.main import create_app


class FakeEngine:
    """Test-only injected engine. The running application has no mock configuration."""
    ready = True
    reason = "test engine"
    model_id = "test-model:v1"

    def load(self):
        pass

    def extract(self, content):
        if not self.ready:
            raise DomainError("model_not_ready", "模型尚未就绪", 503)
        if content == b"bad":
            raise DomainError("no_face", "没有人脸")
        vector = np.zeros(512, np.float32)
        if content.startswith(b"A"):
            vector[0] = 1
        elif content.startswith(b"B"):
            vector[1] = 1
        elif content.startswith(b"mix"):
            vector[:2] = 1 / np.sqrt(2)
        else:
            vector[2] = 1
        return FaceSample(vector, b"jpeg-fixture", hashlib.sha256(content).hexdigest(), {})


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path / "data", model_dir=tmp_path / "models")


@pytest.fixture
def engine():
    return FakeEngine()


@pytest.fixture
def client(settings, engine):
    with TestClient(create_app(settings, engine), headers={"X-FaceRecall-Client": "1"}) as session:
        yield session
