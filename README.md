# Chat Application

A real-time WebSocket-based chat application with MongoDB backend, featuring **custom Stack data structure** for undo functionality, direct and group chats, and user status management.

## 🛠️ Tech Stack

- **Framework**: FastAPI (Python)
- **Real-time**: WebSocket connections
- **Database**: MongoDB (Motor async driver)
- **Schema**: Pydantic models
- **Authentication**: Session-based (user_id tracking)
- **Frontend**: HTML/CSS/JavaScript (WebSocket client)
- **Testing**: pytest

## 📁 Project Structure

```
chat_app/
├── main.py              # FastAPI app with WebSocket endpoints
├── database.py          # MongoDB connection
├── models.py            # Pydantic models + custom Stack
├── consumer.py          # RabbitMQ consumer (optional)
├── test_main.py         # Pyth tests
├── static/              # Frontend files
│   ├── index.html
│   ├── css/
│   └── js/
└── README.md
```

## 🗄️ Data Structures

### Custom Stack (LIFO)

**File**: `models.py`

```python
class Stack:
    _list: List[str]        # Internal storage
    
    def push(item: str):    # O(1) - Add to top
    def pop() -> str:       # O(1) - Remove from top
    def peek() -> str:      # O(1) - View top
    def is_empty() -> bool: # O(1) - Check empty
    def to_list() -> List:  # Export for persistence
```

**Purpose**: Undo sent messages (LIFO - Last sent = First to undo)

**Example**:
```python
undo_stack = Stack()
undo_stack.push("message_id_1")  # First message
undo_stack.push("message_id_2")  # Second message
undo_stack.push("message_id_3")  # Third message

undo_stack.pop()  # Returns "message_id_3" (most recent)
```

### MongoDB Collections

#### Messages
```javascript
{
  _id: "msg_123",
  chat_id: "chat_456",
  sender_id: "user_789",
  text: "Hello!",
  created_at: ISODate("2026-02-04T10:30:00Z"),
  order_key: 1  // Optional ordering
}
```

#### Chats (ChatMetadata)
```javascript
{
  _id: "chat_456",
  type: "direct" | "group",
  name: "Team Chat" (optional),
  participants: ["user_123", "user_456"],
  created_at: ISODate(...),
  last_message_at: ISODate(...)
}
```

#### User Status
```javascript
{
  _id: "user_789",
  status_index: 0,  // 0=Online, 1=Busy, 2=Away, 3=Offline
  is_active: 1,      // 1=active, 0=inactive
  last_active_at: ISODate(...)
}
```

**Statuses**: `['Online', 'Busy', 'Away', 'Offline']` (cycled via modulo)

## 💻 Implementation Details

### WebSocket Architecture

```
Client 1 ←→ WebSocket ←→ FastAPI Server ←→ MongoDB
Client 2 ←→ WebSocket ←→       ↑
Client 3 ←→ WebSocket ←→       └─→ Broadcast to all
```

**Connection Flow**:
1. Client connects: `ws://localhost:8000/ws/{user_id}`
2. Server stores connection in active connections dict
3. Client sends message via WebSocket
4. Server saves to MongoDB
5. Server broadcasts to all participants
6. Clients receive and display

### Custom Stack for Undo

**Usage in Chat**:
```python
# User sends 3 messages
user_undo_stack.push("msg_id_1")
user_undo_stack.push("msg_id_2")
user_undo_stack.push("msg_id_3")

# User undoes (removes last message)
msg_to_delete = user_undo_stack.pop()  # "msg_id_3"
await messages_collection.delete_one({"_id": msg_to_delete})
```

**Why Stack?**
- LIFO matches user expectation (undo recent first)
- O(1) push/pop operations
- Simple implementation
- Easy persistence via `to_list()`

### Status Cycling (Modulo Arithmetic)

```python
def cycle_status(user_status: UserStatus) -> UserStatus:
    if user_status.is_active == 0:
        return user_status
    
    # Cycle: Online → Busy → Away → Offline → Online
    user_status.status_index = (user_status.status_index + 1) % len(STATUSES)
    return user_status
```

**Complexity**: O(1)

### Chat Types

**Direct Chat**:
- Type: `ChatType.DIRECT`
- Participants: 2 users
- Auto-named: "User A & User B"

**Group Chat**:
- Type: `ChatType.GROUP`
- Participants: 2+ users
- Named by creator
- Created via: `POST /chats/groups`

### Markers (Date Separators)

```python
class Marker(BaseModel):
    type: str        # "date", "context"
    label: str       # "--- Yesterday ---"
```

Inserted between messages for visual organization:
```
--- Today ---
[Message 1]
[Message 2]
--- Yesterday ---
[Message 3]
```

## 🔌 API Endpoints

### WebSocket
- `WS /ws/{user_id}` - Real-time chat connection

### Messages
- `POST /chats/{chat_id}/messages` - Send message
- `GET /chats/{chat_id}/history` - Get chat history
- `DELETE /messages/{message_id}` - Delete message
- `POST /messages/{user_id}/undo` - Undo last message

### Chats
- `GET /chats/{user_id}` - Get user's chats
- `POST /chats/groups` - Create group chat
- `POST /chats/{chat_id}/markers` - Add marker

### User Status
- `GET /status/{user_id}` - Get user status
- `PUT /status/{user_id}` - Update status
- `POST /status/{user_id}/cycle` - Cycle to next status

## 🚀 Setup & Installation

### Prerequisites
- Python 3.8+
- MongoDB running on localhost:27017

### Installation

1. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Start MongoDB**:
   ```bash
   mongod
   ```

3. **Configure database** (optional, defaults to localhost):
   ```python
   # database.py
   MONGO_URL = "mongodb://localhost:27017"
   DB_NAME = "chat_app"
   ```

4. **Run server**:
   ```bash
   python main.py
   ```
   Server: `http://localhost:8000`

5. **Open frontend**:
   Navigate to `http://localhost:8000/static/index.html`

## 🌟 Features

- ✅ Real-time bidirectional communication
- ✅ Custom Stack for undo functionality
- ✅ Direct and group chats
- ✅ User status with cycling
- ✅ Message markers (date separators)
- ✅ MongoDB persistence
- ✅ WebSocket connection management
- ✅ Broadcast to multiple clients

## 📊 Data Flow

### Send Message
```
User → WebSocket → FastAPI
                      ↓
                Save to MongoDB
                      ↓
      Broadcast to all chat participants
                      ↓
           Update client UIs
```

### Undo Message
```
User clicks Undo → POST /messages/{user_id}/undo
                             ↓
                    Pop from Stack (O(1))
                             ↓
              Delete from MongoDB by ID
                             ↓
                    Return UndoResponse
```

## 💡 Key Insights

**Why WebSocket?**
- Real-time updates without polling
- Bidirectional communication
- Lower latency than HTTP

**Why Custom Stack?**
- Educational: Demonstrates data structure usage
- Control: Can customize push/pop behavior
- Simple: Python list wrapper

**Why MongoDB?**
- Flexible schema for chat messages
- Fast document retrieval
- Async driver (Motor) for non-blocking I/O

## 📝 Testing

Run tests with pytest:
```bash
pytest test_main.py -v
```

Tests cover:
- WebSocket connections
- Message sending/receiving
- Undo functionality
- Chat creation
- Status updates

## 🔧 Customization

### Add New Status
```python
STATUSES = ['Online', 'Busy', 'Away', 'Offline', 'Do Not Disturb']
```

### Change Stack Capacity
```python
class Stack:
    def __init__(self, max_size=100):  # Limit undo depth
        self._list = []
        self.max_size = max_size
```

### Add Message Reactions
```python
class Message(BaseModel):
    reactions: Dict[str, int] = {}  # {emoji: count}
```

## 📈 Performance

### Stack Operations
| Operation | Time | Space |
|-----------|------|-------|
| push | O(1) | O(1) |
| pop | O(1) | O(1) |
| peek | O(1) | O(1) |

### Database  Queries
- Get messages: O(log n) with index on `chat_id`
- Delete message: O(1) with index on `_id`
- Update status: O(1) with index on `_id`

## 📖 Usage Example

### Client-side WebSocket
```javascript
const ws = new WebSocket('ws://localhost:8000/ws/user_123');

ws.onmessage = (event) => {
    const message = JSON.parse(event.data);
    displayMessage(message);
};

function sendMessage(text) {
    ws.send(JSON.stringify({
        chat_id: 'chat_456',
        text: text
    }));
}
```

### Undo Last Message
```python
# Client HTTP request
response = requests.post('http://localhost:8000/messages/user_123/undo')
# Response: {"success": true, "message_id": "msg_789", "message": "Message undone"}
```

