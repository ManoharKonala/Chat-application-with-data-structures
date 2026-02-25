"""
Integration tests for the chat application.
Tests WebSocket messaging, undo, markers, and status management.
"""
import pytest
import asyncio
from fastapi.testclient import TestClient
from httpx import AsyncClient, ASGITransport
import json

from main import app
from database import connect_db, close_db, get_messages_collection, get_chats_collection, get_users_collection, get_undo_stacks_collection


@pytest.fixture(scope="function")
async def cleanup_db():
    """Clean up database before each test. Not autouse to avoid loop scope issues."""
    await connect_db()
    
    # Clear all collections
    messages_col = get_messages_collection()
    chats_col = get_chats_collection()
    users_col = get_users_collection()
    undo_stacks_col = get_undo_stacks_collection()
    
    await messages_col.delete_many({})
    await chats_col.delete_many({})
    await users_col.delete_many({})
    await undo_stacks_col.delete_many({})
    
    yield
    
    # Clean up after test
    await messages_col.delete_many({})
    await chats_col.delete_many({})
    await users_col.delete_many({})
    await undo_stacks_col.delete_many({})


@pytest.fixture(scope="function")
async def async_client(cleanup_db):
    """Fixture for async HTTP client. Depends on cleanup_db."""
    await connect_db()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    await close_db()


@pytest.mark.asyncio
async def test_health_check():
    """Test the root health check endpoint."""
    async with AsyncClient(app=app, base_url="http://test") as client:
        response = await client.get("/")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "running"


@pytest.mark.asyncio
async def test_add_marker():
    """Test adding a marker after a message."""
    async with AsyncClient(app=app, base_url="http://test") as client:
        # Create a chat first
        chats_col = get_chats_collection()
        await chats_col.insert_one({
            '_id': 'chat_test_1',
            'messages': ['msg_1', 'msg_2'],
            'markers_after': {}
        })
        
        # Add marker
        response = await client.post(
            "/chats/chat_test_1/markers",
            json={
                "after_msg_id": "msg_1",
                "marker": {
                    "type": "date",
                    "label": "--- Yesterday ---"
                }
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        
        # Verify marker was added
        chat = await chats_col.find_one({'_id': 'chat_test_1'})
        assert 'msg_1' in chat['markers_after']
        assert len(chat['markers_after']['msg_1']) == 1
        assert chat['markers_after']['msg_1'][0]['label'] == "--- Yesterday ---"


@pytest.mark.asyncio
async def test_undo_message():
    """Test undoing the last sent message (LIFO)."""
    async with AsyncClient(app=app, base_url="http://test") as client:
        # Setup: Create message, chat, and undo stack
        messages_col = get_messages_collection()
        chats_col = get_chats_collection()
        undo_stacks_col = get_undo_stacks_collection()
        
        msg_id = "msg_undo_test_1"
        
        await messages_col.insert_one({
            '_id': msg_id,
            'chat_id': 'chat_undo_1',
            'sender_id': 'user_undo_1',
            'text': 'Test message',
            'created_at': '2024-01-01T00:00:00',
            'order_key': 1000
        })
        
        await chats_col.insert_one({
            '_id': 'chat_undo_1',
            'messages': [msg_id],
            'markers_after': {}
        })
        
        await undo_stacks_col.insert_one({
            '_id': 'undo_user_undo_1',
            'stack': [msg_id]
        })
        
        # Undo the message
        response = await client.post(
            "/chats/chat_undo_1/undo?user_id=user_undo_1"
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["message_id"] == msg_id
        
        # Verify message was deleted
        message = await messages_col.find_one({'_id': msg_id})
        assert message is None
        
        # Verify removed from chat
        chat = await chats_col.find_one({'_id': 'chat_undo_1'})
        assert msg_id not in chat['messages']
        
        # Verify removed from undo stack
        undo_doc = await undo_stacks_col.find_one({'_id': 'undo_user_undo_1'})
        assert msg_id not in undo_doc['stack']


@pytest.mark.asyncio
async def test_cycle_status():
    """Test cycling user status."""
    async with AsyncClient(app=app, base_url="http://test") as client:
        # Initial status should be 'Online' (index 0)
        response = await client.post("/users/user_status_1/status/cycle")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "Busy"  # Cycled to index 1
        assert data["status_index"] == 1
        
        # Cycle again
        response = await client.post("/users/user_status_1/status/cycle")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "Away"  # Cycled to index 2
        assert data["status_index"] == 2
        
        # Cycle again
        response = await client.post("/users/user_status_1/status/cycle")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "Offline"  # Cycled to index 3
        assert data["status_index"] == 3
        
        # Cycle again (should wrap around to 0)
        response = await client.post("/users/user_status_1/status/cycle")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "Online"  # Wrapped to index 0
        assert data["status_index"] == 0


@pytest.mark.asyncio
async def test_update_status():
    """Test updating user status directly."""
    async with AsyncClient(app=app, base_url="http://test") as client:
        # Set status to 'Away' (index 2)
        response = await client.patch(
            "/users/user_status_2/status",
            json={"status_index": 2}
        )
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "Away"
        assert data["status_index"] == 2
        
        # Set is_active to 0
        response = await client.patch(
            "/users/user_status_2/status",
            json={"is_active": 0}
        )
        assert response.status_code == 200
        data = response.json()
        assert data["is_active"] == 0


@pytest.mark.asyncio
async def test_get_chat_history():
    """Test retrieving chat history with messages and markers."""
    async with AsyncClient(app=app, base_url="http://test") as client:
        # Setup: Create messages and chat with markers
        messages_col = get_messages_collection()
        chats_col = get_chats_collection()
        
        from datetime import datetime
        
        await messages_col.insert_many([
            {
                '_id': 'msg_hist_1',
                'chat_id': 'chat_hist_1',
                'sender_id': 'user_a',
                'text': 'Hello',
                'created_at': datetime(2024, 1, 1, 10, 0, 0),
                'order_key': 1000
            },
            {
                '_id': 'msg_hist_2',
                'chat_id': 'chat_hist_1',
                'sender_id': 'user_b',
                'text': 'Hi there',
                'created_at': datetime(2024, 1, 1, 11, 0, 0),
                'order_key': 2000
            }
        ])
        
        await chats_col.insert_one({
            '_id': 'chat_hist_1',
            'messages': ['msg_hist_1', 'msg_hist_2'],
            'markers_after': {
                'msg_hist_1': [
                    {'type': 'date', 'label': '--- Today ---'}
                ]
            }
        })
        
        # Get history
        response = await client.get("/chats/chat_hist_1/history")
        assert response.status_code == 200
        history = response.json()
        
        # Should have: marker, msg_hist_1, msg_hist_2
        assert len(history) == 3
        assert history[0]['type'] == 'marker'
        assert history[0]['data']['label'] == '--- Today ---'
        assert history[1]['type'] == 'message'
        assert history[1]['data']['id'] == 'msg_hist_1'
        assert history[2]['type'] == 'message'
        assert history[2]['data']['id'] == 'msg_hist_2'


@pytest.mark.asyncio
async def test_create_group_and_list_chats():
    """Test creating a group chat and retrieving it in the list."""
    async with AsyncClient(app=app, base_url="http://test") as client:
        # Create a group
        response = await client.post(
            "/chats/group?creator_id=user_group_creator",
            json={
                "name": "Test Group",
                "participants": ["user_group_member_1", "user_group_member_2"]
            }
        )
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        chat_id = data["chat_id"]
        
        # Verify creator sees the chat
        response = await client.get("/users/user_group_creator/chats")
        assert response.status_code == 200
        chats = response.json()
        assert any(c["id"] == chat_id for c in chats)
        assert chats[0]["name"] == "Test Group"
        assert chats[0]["type"] == "group"
        
        # Verify member sees the chat
        response = await client.get("/users/user_group_member_1/chats")
        assert response.status_code == 200
        chats = response.json()
        assert any(c["id"] == chat_id for c in chats)

@pytest.mark.asyncio
async def test_create_direct_chat():
    """Test creating a direct chat (DM)."""
    async with AsyncClient(app=app, base_url="http://test") as client:
        # Create DM
        response = await client.post(
            "/chats/direct?user_id_1=alice&user_id_2=bob"
        )
        assert response.status_code == 200
        data = response.json()
        chat_id = data["chat_id"]
        
        # Verify it exists for Alice
        response = await client.get("/users/alice/chats")
        chats = response.json()
        assert any(c["id"] == chat_id for c in chats)
        assert chats[0]["type"] == "direct"
        
        # Verify creating same DM returns same ID
        response = await client.post(
            "/chats/direct?user_id_1=bob&user_id_2=alice"
        )
        data2 = response.json()
        assert data2["chat_id"] == chat_id
        assert data2["is_new"] is False


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
