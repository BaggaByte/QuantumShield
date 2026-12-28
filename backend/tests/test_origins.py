import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.main import app


@pytest.mark.parametrize("value", [
    "https://chat.example, http://localhost:5173",
    '["https://chat.example","http://localhost:5173"]',
])
def test_compose_and_json_origins(monkeypatch, value):
    monkeypatch.setenv("ALLOWED_ORIGINS", value)
    config = Settings(_env_file=None)
    assert config.allowed_origins == ["https://chat.example", "http://localhost:5173"]


@pytest.mark.parametrize("value", ["*", "null", "", "https://user@site.example", "https://app.example/path"])
def test_invalid_origin(value):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, allowed_origins=value)


def test_unknown_browser_denied_before_room_handling():
    with TestClient(app) as client:
        headers = {"origin": "https://unrelated-preview.vercel.app"}
        assert "access-control-allow-origin" not in client.get("/health", headers=headers).headers
        with pytest.raises(WebSocketDisconnect) as rejected:
            with client.websocket_connect("/ws/room/TEST", headers=headers):
                pytest.fail("unexpected socket")
        assert rejected.value.code == 1008
