"""
Main FastAPI application with WebSocket and REST endpoints.
Implements real-time chat with undo, markers, and status management.
"""
import asyncio
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from typing import Dict, List
from datetime import datetime

from database import connect_db, close_db, get_messages_collection, get_chats_collection, get_users_collection, get_undo_stacks_collection
from models import (
    Stack, Message, Marker, UserStatus, ChatHistoryItem, MessageType,
    AddMarkerRequest, UndoResponse, StatusUpdateRequest, CreateGroupRequest,
    SignupRequest, LoginRequest, AuthResponse,
    cycle_status, STATUSES
)
import hashlib
from consumer import consumer_worker
import uuid
from fastapi.staticfiles import StaticFiles


# FastAPI app instance
app = FastAPI(title="Chat Application API", version="1.0.0")

app.mount("/static", StaticFiles(directory="static"), name="static")

# Enable CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Active WebSocket connections: user_id -> WebSocket (O(1) lookups)
active_connections: Dict[str, WebSocket] = {}

# Message queue for producer-consumer pattern
msg_queue: asyncio.Queue = asyncio.Queue()

# Background consumer task
consumer_task = None


@app.on_event("startup")
async def startup_event():
    """Initialize database and start background consumer."""
    global consumer_task
    
    try:
        await connect_db()
        # Start background consumer worker only if DB connected
        consumer_task = asyncio.create_task(consumer_worker(msg_queue, active_connections))
        print("Application started successfully with database")
    except Exception as e:
        print(f"Warning: Could not connect to MongoDB: {e}")
        print("Application starting in limited mode (static files only)")



@app.on_event("shutdown")
async def shutdown_event():
    """Clean up connections and tasks."""
    global consumer_task
    
    if consumer_task:
        consumer_task.cancel()
        try:
            await consumer_task
        except asyncio.CancelledError:
            pass
    
    await close_db()
    print("Application shutdown complete")


@app.get("/")
async def root():
    """Health check endpoint."""
    return {
        "status": "running",
        "service": "Chat Application API",
        "version": "1.0.0"
    }


# --- Authentication Endpoints ---

def hash_password(password: str) -> str:
    """Simple password hashing using SHA256."""
    return hashlib.sha256(password.encode()).hexdigest()


@app.post("/auth/signup", response_model=AuthResponse)
async def signup(request: SignupRequest):
    """Register a new user."""
    users_col = get_users_collection()
    
    # Check if username already exists
    existing = await users_col.find_one({"_id": request.username})
    if existing:
        return AuthResponse(
            success=False,
            message="Username already taken. Please choose another."
        )
    
    # Create new user
    user_doc = {
        "_id": request.username,
        "password_hash": hash_password(request.password),
        "display_name": request.display_name or request.username,
        "status_index": 0,
        "is_active": 1,
        "created_at": datetime.utcnow(),
        "last_active_at": datetime.utcnow()
    }
    
    await users_col.insert_one(user_doc)
    
    return AuthResponse(
        success=True,
        user_id=request.username,
        display_name=user_doc["display_name"],
        message="Account created successfully!"
    )


@app.post("/auth/login", response_model=AuthResponse)
async def login(request: LoginRequest):
    """Authenticate a user."""
    users_col = get_users_collection()
    
    # Find user
    user = await users_col.find_one({"_id": request.username})
    
    if not user:
        return AuthResponse(
            success=False,
            message="User not found. Please sign up first."
        )
    
    # Verify password
    if user.get("password_hash") != hash_password(request.password):
        return AuthResponse(
            success=False,
            message="Incorrect password."
        )
    
    # Update last active
    await users_col.update_one(
        {"_id": request.username},
        {"$set": {"last_active_at": datetime.utcnow(), "is_active": 1}}
    )
    
    return AuthResponse(
        success=True,
        user_id=request.username,
        display_name=user.get("display_name", request.username),
        message="Login successful!"
    )


@app.get("/users")
async def get_all_users():
    """Get list of all known users."""
    users_col = get_users_collection()
    users = await users_col.find({}).to_list(length=100)
    return [
        {
            "user_id": u["_id"],
            "status": STATUSES[u.get("status_index", 0)],
            "is_active": u.get("is_active", 1)
        }
        for u in users
    ]


@app.get("/users/{user_id}/chats")
async def get_user_chats(user_id: str):
    """
    Get all chats where the user is a participant.
    Returns list of chat metadata (id, name, type, last_message).
    """
    chats_col = get_chats_collection()
    
    # query for chats where user_id is in participants list
    cursor = chats_col.find({"participants": user_id}).sort("last_message_at", -1)
    chats = await cursor.to_list(length=100)
    
    results = []
    for chat in chats:
        results.append({
            "id": chat["_id"],
            "name": chat.get("name"),
            "type": chat.get("type", "direct"),
            "participants": chat.get("participants", []),
            "last_message_at": chat.get("last_message_at")
        })
    return results


@app.post("/chats/group")
async def create_group_chat(request: CreateGroupRequest, creator_id: str):
    """Create a new group chat."""
    chats_col = get_chats_collection()
    
    # Ensure creator is in participants
    participants = list(set(request.participants + [creator_id]))
    
    chat_id = f"group_{uuid.uuid4().hex[:8]}"
    
    chat_doc = {
        "_id": chat_id,
        "type": "group",
        "name": request.name,
        "participants": participants,
        "created_at": datetime.utcnow(),
        "last_message_at": datetime.utcnow(),
        "messages": [],
        "markers_after": {}
    }
    
    await chats_col.insert_one(chat_doc)
    
    return {"success": True, "chat_id": chat_id, "name": request.name}


@app.post("/chats/direct")
async def create_direct_chat(user_id_1: str, user_id_2: str):
    """Create or get existing direct chat between two users."""
    chats_col = get_chats_collection()
    
    # Check if DM already exists
    # We look for a direct chat with exactly these two participants
    participants = sorted([user_id_1, user_id_2])
    
    existing_chat = await chats_col.find_one({
        "type": "direct",
        "participants": {"$all": participants, "$size": 2}
    })
    
    if existing_chat:
        return {"success": True, "chat_id": existing_chat["_id"], "is_new": False}
    
    # Create new DM
    chat_id = f"dm_{uuid.uuid4().hex[:8]}"
    chat_doc = {
        "_id": chat_id,
        "type": "direct",
        "participants": participants,
        "created_at": datetime.utcnow(),
        "last_message_at": datetime.utcnow(),
        "messages": [],
        "markers_after": {}
    }
    
    await chats_col.insert_one(chat_doc)
    return {"success": True, "chat_id": chat_id, "is_new": True}


# --- UPDATED WEBSOCKET HANDLER ---

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, user_id: str):
    """
    WebSocket endpoint for real-time messaging.
    """
    await websocket.accept()
    
    # Register connection
    active_connections[user_id] = websocket
    print(f"User {user_id} connected.")
    
    # Update user status to online
    users_col = get_users_collection()
    await users_col.update_one(
        {'_id': user_id},
        {'$set': {'is_active': 1, 'status_index': 0, 'last_active_at': datetime.utcnow()}},
        upsert=True
    )
    
    try:
        while True:
            data = await websocket.receive_json()
            
            if 'chat_id' not in data or 'text' not in data:
                continue
                
            # Verify user works for this chat?
            # ideally validation here, but we'll do it in consumers or just trust for now to keep it fast
            
            await msg_queue.put({
                'type': 'message',
                'user_id': user_id,
                'payload': data
            })
            
    except WebSocketDisconnect:
        print(f"User {user_id} disconnected")
    finally:
        active_connections.pop(user_id, None)



@app.post("/chats/{chat_id}/markers")
async def add_marker(chat_id: str, request: AddMarkerRequest):
    """
    Add a marker after a specific message in the chat.
    Markers are used for date separators, context markers, etc.
    
    O(1) operation: direct update to markers_after map in chat document.
    """
    chats_col = get_chats_collection()
    
    # Verify chat exists
    chat = await chats_col.find_one({'_id': chat_id})
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")
    
    # Add marker to markers_after map (O(1) push to array in nested map)
    marker_dict = request.marker.model_dump()
    await chats_col.update_one(
        {'_id': chat_id},
        {'$push': {f'markers_after.{request.after_msg_id}': marker_dict}}
    )
    
    return {
        "success": True,
        "message": f"Marker added after message {request.after_msg_id}"
    }


@app.post("/chats/{chat_id}/undo")
async def undo_message(chat_id: str, user_id: str):
    """
    Undo the last sent message by the user (LIFO).
    
    O(1) operations: pop from stack, delete from message store, remove from chat list.
    Uses Stack data structure for LIFO undo behavior.
    """
    undo_stacks_col = get_undo_stacks_collection()
    messages_col = get_messages_collection()
    chats_col = get_chats_collection()
    
    # Get user's undo stack
    undo_stack_id = f"undo_{user_id}"
    undo_doc = await undo_stacks_col.find_one({'_id': undo_stack_id})
    
    if not undo_doc or not undo_doc.get('stack'):
        raise HTTPException(status_code=400, detail="No messages to undo")
    
    # Pop last message from stack (LIFO - O(1))
    stack = Stack(undo_doc['stack'])
    try:
        msg_id = stack.pop()
    except IndexError:
        raise HTTPException(status_code=400, detail="No messages to undo")
    
    # Verify message belongs to this chat and user
    message = await messages_col.find_one({'_id': msg_id})
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")
    
    if message['chat_id'] != chat_id:
        raise HTTPException(status_code=400, detail="Message does not belong to this chat")
    
    if message['sender_id'] != user_id:
        raise HTTPException(status_code=403, detail="Cannot undo another user's message")
    
    # Delete message from messages collection
    await messages_col.delete_one({'_id': msg_id})
    
    # Remove message ID from chat's messages list
    await chats_col.update_one(
        {'_id': chat_id},
        {'$pull': {'messages': msg_id}}
    )
    
    # Update undo stack
    await undo_stacks_col.update_one(
        {'_id': undo_stack_id},
        {'$set': {'stack': stack.to_list()}}
    )
    
    # Notify connected users about the deletion
    for conn_user_id, ws in active_connections.items():
        try:
            await ws.send_json({
                'type': 'message_deleted',
                'message_id': msg_id,
                'chat_id': chat_id
            })
        except:
            pass
    
    return UndoResponse(
        success=True,
        message_id=msg_id,
        message="Message undone successfully"
    )


@app.get("/chats/{chat_id}/history")
async def get_chat_history(chat_id: str, limit: int = 50, cursor: str = None) -> List[ChatHistoryItem]:
    """
    Get chat history with messages and markers merged in order.
    
    Returns a unified list of messages and markers ordered chronologically.
    Supports pagination via cursor (last message ID).
    """
    chats_col = get_chats_collection()
    messages_col = get_messages_collection()
    
    # Get chat metadata
    chat = await chats_col.find_one({'_id': chat_id})
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")
    
    message_ids = chat.get('messages', [])
    markers_after = chat.get('markers_after', {})
    
    # Apply pagination cursor if provided
    if cursor:
        try:
            cursor_idx = message_ids.index(cursor)
            message_ids = message_ids[cursor_idx + 1:]
        except ValueError:
            pass  # Cursor not found, return from start
    
    # Limit results
    message_ids = message_ids[:limit]
    
    # Fetch message details (batch query)
    messages = await messages_col.find({'_id': {'$in': message_ids}}).to_list(length=len(message_ids))
    message_store = {msg['_id']: msg for msg in messages}
    
    # Build merged history (messages + markers)
    history: List[ChatHistoryItem] = []
    
    for msg_id in message_ids:
        # Add markers that come after this message
        if msg_id in markers_after:
            for marker_dict in markers_after[msg_id]:
                history.append(ChatHistoryItem(
                    type=MessageType.MARKER,
                    data=marker_dict
                ))
        
        # Add the message itself
        if msg_id in message_store:
            msg = message_store[msg_id]
            history.append(ChatHistoryItem(
                type=MessageType.MESSAGE,
                data={
                    'id': msg['_id'],
                    'chat_id': msg['chat_id'],
                    'sender_id': msg['sender_id'],
                    'text': msg['text'],
                    'created_at': msg['created_at'].isoformat()
                }
            ))
    
    return history


@app.post("/users/{user_id}/status/cycle")
async def cycle_user_status(user_id: str):
    """
    Cycle to the next status for the user (if active).
    
    O(1) operation: modulo arithmetic on status_index.
    Only works if is_active == 1.
    """
    users_col = get_users_collection()
    
    # Get user status
    user_doc = await users_col.find_one({'_id': user_id})
    if not user_doc:
        # Create default user status if doesn't exist
        user_status = UserStatus(
            user_id=user_id,
            status_index=0,
            is_active=1,
            last_active_at=datetime.utcnow()
        )
    else:
        user_status = UserStatus(**user_doc)
    
    # Cycle status (O(1) modulo operation)
    user_status = cycle_status(user_status)
    
    # Persist to database
    await users_col.update_one(
        {'_id': user_id},
        {
            '$set': {
                'status_index': user_status.status_index,
                'is_active': user_status.is_active,
                'last_active_at': user_status.last_active_at
            }
        },
        upsert=True
    )
    
    return {
        "user_id": user_id,
        "status": user_status.get_status_name(),
        "status_index": user_status.status_index,
        "is_active": user_status.is_active
    }


@app.patch("/users/{user_id}/status")
async def update_user_status(user_id: str, request: StatusUpdateRequest):
    """
    Update user status directly (set status_index and/or is_active).
    
    O(1) operation: direct field update.
    """
    users_col = get_users_collection()
    
    update_fields = {}
    
    if request.status_index is not None:
        if request.status_index < 0 or request.status_index >= len(STATUSES):
            raise HTTPException(
                status_code=400,
                detail=f"status_index must be between 0 and {len(STATUSES) - 1}"
            )
        update_fields['status_index'] = request.status_index
    
    if request.is_active is not None:
        if request.is_active not in [0, 1]:
            raise HTTPException(status_code=400, detail="is_active must be 0 or 1")
        update_fields['is_active'] = request.is_active
    
    if not update_fields:
        raise HTTPException(status_code=400, detail="No fields to update")
    
    update_fields['last_active_at'] = datetime.utcnow()
    
    # Update database
    await users_col.update_one(
        {'_id': user_id},
        {'$set': update_fields},
        upsert=True
    )
    
    # Get updated user status
    user_doc = await users_col.find_one({'_id': user_id})
    user_status = UserStatus(**user_doc)
    
    return {
        "user_id": user_id,
        "status": user_status.get_status_name(),
        "status_index": user_status.status_index,
        "is_active": user_status.is_active
    }


@app.get("/users/{user_id}/status")
async def get_user_status(user_id: str):
    """Get current user status."""
    users_col = get_users_collection()
    
    user_doc = await users_col.find_one({'_id': user_id})
    if not user_doc:
        raise HTTPException(status_code=404, detail="User not found")
    
    user_status = UserStatus(**user_doc)
    
    return {
        "user_id": user_id,
        "status": user_status.get_status_name(),
        "status_index": user_status.status_index,
        "is_active": user_status.is_active,
        "last_active_at": user_status.last_active_at.isoformat()
    }
