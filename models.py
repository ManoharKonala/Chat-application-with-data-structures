"""
Data models and structures for the chat application.
"""
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime
from enum import Enum


class Stack:
    """
    Simple LIFO stack wrapper around a list.
    Used for undo functionality (last sent message can be undone first).
    """
    
    def __init__(self, items: Optional[List[str]] = None):
        self._list = items if items is not None else []
    
    def push(self, item: str):
        """Push an item onto the stack. O(1) operation."""
        self._list.append(item)
    
    def pop(self) -> str:
        """Pop the most recent item from the stack. O(1) operation."""
        if not self._list:
            raise IndexError("Cannot pop from empty stack")
        return self._list.pop()
    
    def peek(self) -> Optional[str]:
        """View the top item without removing it."""
        return self._list[-1] if self._list else None
    
    def is_empty(self) -> bool:
        """Check if stack is empty."""
        return len(self._list) == 0
    
    def to_list(self) -> List[str]:
        """Get the underlying list (for persistence)."""
        return self._list.copy()
    
    def __len__(self) -> int:
        return len(self._list)


# Status options available to users
STATUSES = ['Online', 'Busy', 'Away', 'Offline']


class MessageType(str, Enum):
    """Type of content in the chat stream."""
    MESSAGE = "message"
    MARKER = "marker"


class Message(BaseModel):
    """Represents a chat message."""
    id: str = Field(..., alias="_id")
    chat_id: str
    sender_id: str
    text: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    order_key: Optional[int] = None  # Optional for ordering
    
    class Config:
        populate_by_name = True


class Marker(BaseModel):
    """Represents a chat marker (e.g., date separator, context marker)."""
    type: str  # e.g., "date", "context"
    label: str  # e.g., "--- Yesterday ---"


class UserStatus(BaseModel):
    """Represents a user's status."""
    user_id: str = Field(..., alias="_id")
    status_index: int = Field(default=0, ge=0, lt=len(STATUSES))
    is_active: int = Field(default=1, ge=0, le=1)  # 1 = active, 0 = inactive
    last_active_at: datetime = Field(default_factory=datetime.utcnow)
    
    class Config:
        populate_by_name = True
    
    def get_status_name(self) -> str:
        """Get the current status name."""
        return STATUSES[self.status_index]


class ChatType(str, Enum):
    """Type of chat."""
    DIRECT = "direct"
    GROUP = "group"


class ChatMetadata(BaseModel):
    """
    Metadata for a chat conversation.
    Stores name, type, and participants.
    """
    id: str = Field(..., alias="_id")
    type: ChatType = ChatType.DIRECT
    name: Optional[str] = None  # For groups or custom names
    participants: List[str] = []  # List of user_ids
    created_at: datetime = Field(default_factory=datetime.utcnow)
    last_message_at: Optional[datetime] = None
    
    class Config:
        populate_by_name = True


class CreateGroupRequest(BaseModel):
    """Request to create a new group chat."""
    name: str
    participants: List[str]  # Initial members excluding creator (who is added auto)
    
    
class ChatHistoryItem(BaseModel):
    """Unified item in chat history (message or marker)."""
    type: MessageType
    data: Dict[str, Any]


class AddMarkerRequest(BaseModel):
    """Request to add a marker after a specific message."""
    after_msg_id: str
    marker: Marker


class UndoResponse(BaseModel):
    """Response after undo operation."""
    success: bool
    message_id: Optional[str] = None
    message: str


class StatusUpdateRequest(BaseModel):
    """Request to update user status."""
    status_index: Optional[int] = None
    is_active: Optional[int] = None


def cycle_status(user_status: UserStatus) -> UserStatus:
    """
    Cycle to the next status if user is active.
    O(1) operation using modulo arithmetic.
    """
    if user_status.is_active == 0:
        return user_status
    
    user_status.status_index = (user_status.status_index + 1) % len(STATUSES)
    user_status.last_active_at = datetime.utcnow()
    return user_status


# --- Authentication Models ---

class SignupRequest(BaseModel):
    """Request for user registration."""
    username: str = Field(..., min_length=3, max_length=30)
    password: str = Field(..., min_length=4)
    display_name: Optional[str] = None


class LoginRequest(BaseModel):
    """Request for user login."""
    username: str
    password: str


class AuthResponse(BaseModel):
    """Response for auth operations."""
    success: bool
    user_id: Optional[str] = None
    display_name: Optional[str] = None
    message: str
