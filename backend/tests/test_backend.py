"""
QuantumShield - Backend Tests
Tests for room management, WebSocket routing, and API endpoints.
Cryptographic correctness is tested client-side in the browser via the Security Test Center.
"""
import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock
from fastapi.testclient import TestClient
from httpx import AsyncClient, ASGITransport

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app.main import app
from app.rooms.manager import RoomManager, room_manager

# --- Fixtures -----------------------------------------------------------------

@pytest.fixture(autouse=True)
def fresh_room_manager():
    """Reset the shared room manager before each test."""
    room_manager._rooms.clear()
    yield
    room_manager._rooms.clear()

@pytest.fixture
def client():
    return TestClient(app)

# --- Health Check -------------------------------------------------------------

def test_health_endpoint(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert "uptime_seconds" in body
    assert body["version"] == "1.0.0"

# --- Room Management ---------------------------------------------------------

def test_create_room(client):
    r = client.post("/rooms")
    assert r.status_code == 200
    body = r.json()
    assert body["created"] is True
    assert len(body["room_id"]) == 12

def test_get_nonexistent_room(client):
    r = client.get("/rooms/XXXXXXXXXXXX")
    assert r.status_code == 404

def test_get_created_room(client):
    create_r = client.post("/rooms")
    room_id = create_r.json()["room_id"]
    get_r = client.get(f"/rooms/{room_id}")
    assert get_r.status_code == 200
    body = get_r.json()
    assert body["room_id"] == room_id
    assert body["participants"] == 0
    assert body["handshake_complete"] is False

def test_room_manager_create():
    rm = RoomManager(max_rooms=5)
    room = rm.create_room()
    assert room is not None
    assert len(room.room_id) == 12
    assert rm.room_count() == 1

def test_room_manager_max_rooms():
    rm = RoomManager(max_rooms=2)
    rm.create_room()
    rm.create_room()
    with pytest.raises(RuntimeError, match="Maximum room count"):
        rm.create_room()

def test_room_not_full_initially():
    rm = RoomManager()
    room = rm.create_room()
    assert not room.is_full()
    assert room.participant_count() == 0

def test_room_isolation():
    """Participants in different rooms cannot receive each other's data."""
    rm = RoomManager()
    room_a = rm.create_room()
    room_b = rm.create_room()
    
    ws_a1 = AsyncMock()
    ws_b1 = AsyncMock()
    
    r_a, p_a1 = rm.join_room(room_a.room_id, ws_a1)
    r_b, p_b1 = rm.join_room(room_b.room_id, ws_b1)
    
    # Each room has its own participants
    assert room_a.get_other_participant(p_a1.participant_id) is None
    assert room_b.get_other_participant(p_b1.participant_id) is None
    
    # Participant in room A cannot access room B's data
    assert rm.get_room(room_a.room_id) is not rm.get_room(room_b.room_id)

def test_room_full_after_max_participants_join():
    rm = RoomManager()
    room = rm.create_room()
    ws_list = [AsyncMock() for _ in range(room.max_participants)]
    for ws in ws_list:
        rm.join_room(room.room_id, ws)
    assert room.is_full()

def test_join_full_room_raises():
    rm = RoomManager()
    room = rm.create_room()
    ws_list = [AsyncMock() for _ in range(room.max_participants)]
    for ws in ws_list:
        rm.join_room(room.room_id, ws)
    with pytest.raises(ValueError, match="full"):
        rm.join_room(room.room_id, AsyncMock())

def test_leave_room_cleanup():
    rm = RoomManager()
    room = rm.create_room()
    ws = AsyncMock()
    _, p = rm.join_room(room.room_id, ws)
    updated = rm.leave_room(room.room_id, p.participant_id)
    # Room deleted when empty
    assert updated is None
    assert rm.get_room(room.room_id) is None

def test_participant_roles():
    rm = RoomManager()
    room = rm.create_room()
    ws1, ws2 = AsyncMock(), AsyncMock()
    _, p1 = rm.join_room(room.room_id, ws1)
    _, p2 = rm.join_room(room.room_id, ws2)
    assert p1.role == "hub"
    assert p2.role == "spoke"

# --- Security Status ---------------------------------------------------------

def test_security_status(client):
    r = client.get("/api/security/status")
    assert r.status_code == 200
    body = r.json()
    assert body["server_stores_plaintext"] is False
    assert body["server_stores_keys"] is False
    assert body["relay_only"] is True
    assert "classical" in body["supported_modes"]
    assert "hybrid" in body["supported_modes"]

# --- Benchmark Config ---------------------------------------------------------

def test_benchmark_config(client):
    r = client.get("/api/benchmarks/config")
    assert r.status_code == 200
    body = r.json()
    assert "classical" in body["supported_modes"]
    assert "hybrid" in body["supported_modes"]
    assert body["max_trials"] > 0
    assert len(body["supported_message_sizes"]) > 0

# --- Crypto Design Constraints -----------------------------------------------

def test_server_does_not_store_keys():
    """The server has no key storage; verify at code level."""
    import app.rooms.manager as rm_module
    import app.websocket.handler as ws_module
    import inspect
    
    room_src = inspect.getsource(rm_module)
    ws_src = inspect.getsource(ws_module)
    
    # These terms should not appear in server-side code
    forbidden_terms = ["aes_key", "session_key", "private_key", "plaintext_message"]
    for term in forbidden_terms:
        assert term not in room_src, f"Forbidden term '{term}' found in room manager"
        assert term not in ws_src, f"Forbidden term '{term}' found in websocket handler"

# --- Zero-Knowledge Push Notification Tests ----------------------------------

def test_vapid_public_key_endpoint(client):
    r = client.get("/api/push/vapid-public-key")
    assert r.status_code == 200
    body = r.json()
    assert "public_key" in body
    assert len(body["public_key"]) >= 80

def test_push_subscribe_and_unsubscribe(client):
    # Register subscription
    sub_payload = {
        "room_id": "TESTROOM",
        "participant_id": "test-pid-1",
        "subscription": {
            "endpoint": "https://fcm.googleapis.com/fcm/send/test-sub-token",
            "keys": {
                "p256dh": "BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4Ywf_00qv80AbkkH350dB8-Aa28a0SJ_SMQgh9nWfVVRF5iU5GQW0Pec",
                "auth": "tBHItJI5svbpez7KI4CCXg",
            },
        },
    }
    from app.push import push_manager
    assert client.post("/api/push/subscribe", json=sub_payload).status_code == 403
    room = room_manager.create_room()
    with client.websocket_connect(f"/ws/room/{room.room_id}") as ws:
        join = ws.receive_json()
        assert "push_token" not in join["participants"][0]
        auth = {"Authorization": "Bearer " + join["push_token"]}
        identity = {"room_id": room.room_id, "participant_id": join["participant_id"]}
        sub_payload.update(identity)
        assert client.post("/api/push/subscribe", json=sub_payload).status_code == 403
        assert client.post("/api/push/subscribe", json=sub_payload, headers=auth).status_code == 200
        assert push_manager.get_subscription_count(room.room_id) == 1
        with client.websocket_connect(f"/ws/room/{room.room_id}") as other:
            wrong = {"Authorization": "Bearer " + other.receive_json()["push_token"]}
            assert client.post("/api/push/unsubscribe", json=identity, headers=wrong).status_code == 403
        assert client.post("/api/push/unsubscribe", json=identity, headers=auth).status_code == 200
        assert push_manager.get_subscription_count(room.room_id) == 0
        assert client.post("/api/push/subscribe", json=sub_payload, headers=auth).status_code == 200
    assert push_manager.get_subscription_count(room.room_id) == 0
    assert client.post("/api/push/subscribe", json=sub_payload, headers=auth).status_code == 403

# --- Security & Hardening Tests -----------------------------------------------

def test_security_headers_present(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert "Content-Security-Policy" in r.headers
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]

def test_system_logs_endpoint_removed(client):
    """Ensure that the unauthenticated /api/system/logs endpoint is eliminated."""
    r = client.get("/api/system/logs")
    assert r.status_code == 404

def test_push_ssrf_rejection(client):
    """Ensure untrusted endpoints and non-HTTPS URLs are rejected by PushManager."""
    untrusted_payload = {
        "room_id": "TESTROOM",
        "participant_id": "test-pid-ssrf",
        "subscription": {
            "endpoint": "http://169.254.169.254/latest/meta-data/",
            "keys": {"p256dh": "key", "auth": "auth"},
        },
    }
    room = room_manager.create_room()
    _, member = room_manager.join_room(room.room_id, MagicMock())
    headers = {"Authorization": "Bearer " + member.push_token}
    identity = dict(room_id=room.room_id, participant_id=member.participant_id)
    r = client.post("/api/push/subscribe", json={**untrusted_payload, **identity}, headers=headers)
    assert r.status_code == 400

    attacker_domain = {
        "room_id": "TESTROOM",
        "participant_id": "test-pid-ssrf2",
        "subscription": {
            "endpoint": "https://malicious-domain.com/collect",
            "keys": {"p256dh": "key", "auth": "auth"},
        },
    }
    r2 = client.post("/api/push/subscribe", json={**attacker_domain, **identity}, headers=headers)
    assert r2.status_code == 400

def test_unjoined_room_expiration():
    """Unjoined rooms must be cleaned up when their TTL expires."""
    rm = RoomManager()
    room = rm.create_room(unjoined_ttl=0.1)
    # Simulate time passing
    room.created_at -= 1.0
    expired = rm.cleanup_expired_rooms(unjoined_ttl=0.1)
    assert expired == 1
    assert rm.get_room(room.room_id) is None

# --- WebSocket Handler Integration Tests -------------------------------------

def test_websocket_room_lifecycle(client):
    """Test full WebSocket join, participant list, role assignment, messaging, and handshake enforcement."""
    # Create room
    create_r = client.post("/rooms")
    room_id = create_r.json()["room_id"]

    # 1. Hub connects
    with client.websocket_connect(f"/ws/room/{room_id}") as hub_ws:
        hub_joined = hub_ws.receive_json()
        assert hub_joined["type"] == "room_joined"
        assert hub_joined["role"] == "hub"
        hub_id = hub_joined["participant_id"]
        assert hub_joined["hub_id"] == hub_id

        # 2. Spoke connects
        with client.websocket_connect(f"/ws/room/{room_id}") as spoke_ws:
            spoke_joined = spoke_ws.receive_json()
            assert spoke_joined["type"] == "room_joined"
            assert spoke_joined["role"] == "spoke"
            spoke_id = spoke_joined["participant_id"]
            assert spoke_joined["hub_id"] == hub_id

            # Hub receives updated roster notification
            hub_roster_update = hub_ws.receive_json()
            assert hub_roster_update["type"] == "participant_list"
            assert hub_roster_update["peer_joined"] == spoke_id
            assert hub_roster_update["participant_count"] == 2

            # 3. Spoke relays message to Hub
            spoke_ws.send_json({
                "type": "encrypted_message",
                "to": "hub",
                "payload": {"ciphertext": "abc123enc", "nonce": "nonce123"},
                "meta": {"messageId": "msg-1", "sessionId": "sess-1", "sequenceNumber": 1},
            })
            hub_msg = hub_ws.receive_json()
            assert hub_msg["type"] == "encrypted_message"
            assert hub_msg["from"] == spoke_id
            assert hub_msg["payload"]["ciphertext"] == "abc123enc"

            # 4. Spoke attempts handshake_done -> Must be REJECTED (only hub can finalize)
            spoke_ws.send_json({"type": "handshake_done"})
            spoke_err = spoke_ws.receive_json()
            assert spoke_err["type"] == "error"
            assert "Only the room hub can finalize handshake" in spoke_err["message"]

            # 5. Hub declares handshake_done -> Both receive session_established
            hub_ws.send_json({"type": "handshake_done"})
            hub_session = hub_ws.receive_json()
            spoke_session = spoke_ws.receive_json()
            assert hub_session["type"] == "session_established"
            assert spoke_session["type"] == "session_established"

def test_websocket_nonexistent_room(client):
    """Connecting to a nonexistent room must result in an error message and socket close."""
    with client.websocket_connect("/ws/room/NONEXISTENT12") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error"
        assert "not found" in msg["message"]

def test_websocket_malformed_json(client):
    """Sending malformed JSON over WebSocket returns an explicit error without crashing."""
    create_r = client.post("/rooms")
    room_id = create_r.json()["room_id"]

    with client.websocket_connect(f"/ws/room/{room_id}") as ws:
        ws.receive_json()  # room_joined
        ws.send_text("this is not json { [")
        err = ws.receive_json()
        assert err["type"] == "error"
        assert "Invalid JSON" in err["message"]

def test_websocket_oversized_message_rejected(client):
    """Sending a message larger than MAX_MESSAGE_BYTES (256KB) returns an error without crashing."""
    create_r = client.post("/rooms")
    room_id = create_r.json()["room_id"]

    with client.websocket_connect(f"/ws/room/{room_id}") as ws:
        ws.receive_json()  # room_joined
        oversized = "x" * (270 * 1024)
        ws.send_text(oversized)
        err = ws.receive_json()
        assert err["type"] == "error"
        assert "Message too large" in err["message"]

def test_websocket_peer_leave_broadcast(client):
    """When a participant disconnects, remaining participants receive an updated roster with peer_left."""
    create_r = client.post("/rooms")
    room_id = create_r.json()["room_id"]

    with client.websocket_connect(f"/ws/room/{room_id}") as hub_ws:
        hub_joined = hub_ws.receive_json()
        assert hub_joined["role"] == "hub"

        with client.websocket_connect(f"/ws/room/{room_id}") as spoke_ws:
            spoke_joined = spoke_ws.receive_json()
            spoke_id = spoke_joined["participant_id"]
            # Hub sees spoke join
            hub_roster_join = hub_ws.receive_json()
            assert hub_roster_join["peer_joined"] == spoke_id

        # Spoke exits context manager -> disconnected
        hub_roster_leave = hub_ws.receive_json()
        assert hub_roster_leave["type"] == "participant_list"
        assert hub_roster_leave["peer_left"] == spoke_id
        assert hub_roster_leave["participant_count"] == 1

def test_websocket_set_identity_broadcast(client):
    """Setting identity updates participant alias and fingerprint across the room."""
    create_r = client.post("/rooms")
    room_id = create_r.json()["room_id"]

    with client.websocket_connect(f"/ws/room/{room_id}") as hub_ws:
        hub_ws.receive_json()  # room_joined

        with client.websocket_connect(f"/ws/room/{room_id}") as spoke_ws:
            spoke_ws.receive_json()  # room_joined
            hub_ws.receive_json()    # participant_list (join)

            spoke_ws.send_json({
                "type": "set_identity",
                "alias": "Agent-Cipher",
                "fingerprint": "QS·ABCD·1234",
            })

            # Both hub and spoke receive updated participant list
            spoke_update = spoke_ws.receive_json()
            hub_update = hub_ws.receive_json()

            assert spoke_update["type"] == "participant_list"
            assert hub_update["type"] == "participant_list"
            spoke_entry = next(p for p in hub_update["participants"] if p["alias"] == "Agent-Cipher")
            assert spoke_entry["fingerprint"] == "QS·ABCD·1234"


def test_idle_socket_expires(client, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "room_ttl_seconds", 0.25)
    room = room_manager.create_room()
    with client.websocket_connect(f"/ws/room/{room.room_id}") as ws:
        assert ws.receive_json()["type"] == "room_joined"
        assert ws.receive()["code"] == 4004
    assert room_manager.room_count() == 0


def test_invalid_message_does_not_break_connection(client):
    room = room_manager.create_room()
    with client.websocket_connect(f"/ws/room/{room.room_id.lower()}") as ws:
        assert ws.receive_json()["type"] == "room_joined"
        for message in [None, [], {"type": []}]:
            ws.send_json(message)
            assert ws.receive_json()["type"] == "error"
    assert room_manager.room_count() == 0


def test_config_limits_must_be_positive():
    from app.config import Settings
    for field in ["max_rooms", "max_participants_per_room", "max_message_size_bytes",
                  "room_ttl_seconds", "unjoined_room_ttl_seconds", "rate_limit_rooms_per_min"]:
        with pytest.raises(ValueError):
            Settings(**{field: 0})


def test_prune_idle_rate_buckets(client, monkeypatch):
    from collections import OrderedDict
    from app.api import routes
    buckets = OrderedDict(stale=[-100.0])
    monkeypatch.setattr(routes, "_ip_room_creations", buckets)
    assert client.post("/rooms").status_code == 200
    assert "stale" not in buckets
