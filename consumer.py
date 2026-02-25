"""
Background consumer worker that processes messages from the asyncio queue.
Implements producer-consumer pattern for non-blocking message handling.
"""
import asyncio
from datetime import datetime
from typing import Dict
from fastapi import WebSocket
from models import Stack
from database import (
    get_messages_collection,
    get_chats_collection,
    get_undo_stacks_collection
)
import uuid


async def consumer_worker(msg_queue: asyncio.Queue, active_connections: Dict[str, WebSocket]):
    """
    Background worker that consumes messages from the queue.
    
    This ensures WebSocket handlers don't block on DB writes.
    Pattern: Producer (WS handler) -> Queue -> Consumer (this worker) -> DB + Forward
    
    Args:
        msg_queue: asyncio.Queue containing message tasks
        active_connections: Dict mapping user_id to WebSocket for message forwarding
    """
    print("Consumer worker started")
    
    while True:
        try:
            # Wait for next task from queue
            task = await msg_queue.get()
            
            if task['type'] == 'message':
                await _handle_message_task(task, active_connections)
            
            # Mark task as done
            msg_queue.task_done()
            
        except Exception as e:
            print(f"Error in consumer worker: {e}")
            # Continue processing even if one message fails


async def _handle_message_task(task: Dict, active_connections: Dict[str, WebSocket]):
    """
    Handle a single message task: persist to DB, update undo stack, and forward.
    
    Args:
        task: Dictionary containing message details
        active_connections: Active WebSocket connections
    """
    try:
        payload = task['payload']
        sender_id = task['user_id']
        chat_id = payload['chat_id']
        text = payload['text']
        recipient_id = payload.get('recipient_id')
        
        # Generate unique message ID
        msg_id = f"msg_{uuid.uuid4().hex[:12]}"
        
        # Create message document
        message_doc = {
            '_id': msg_id,
            'chat_id': chat_id,
            'sender_id': sender_id,
            'text': text,
            'created_at': datetime.utcnow(),
            'order_key': int(datetime.utcnow().timestamp() * 1000)  # Millisecond timestamp
        }
        
        # 1. Persist message to database (O(1) insert)
        messages_col = get_messages_collection()
        await messages_col.insert_one(message_doc)
        
        # 2. Add message ID to chat's ordered list (O(1) append)
        chats_col = get_chats_collection()
        chat_doc = await chats_col.find_one({'_id': chat_id})
        
        # If chat doesn't exist (legacy), assume direct msg and upsert? 
        # For v2 we assume chat exists. But for robustness:
        if not chat_doc:
             # Just create a stub or log warn. 
             # In v2 we prefer chats to be created first via API.
             participants = [sender_id]
             if recipient_id: participants.append(recipient_id)
        else:
             participants = chat_doc.get('participants', [])

        await chats_col.update_one(
            {'_id': chat_id},
            {
                '$push': {'messages': msg_id},
                '$set': {'last_message_at': message_doc['created_at']},
                '$setOnInsert': {'markers_after': {}}
            },
            upsert=True
        )
        
        # 3. Push message ID to sender's undo stack (O(1) push)
        undo_stacks_col = get_undo_stacks_collection()
        undo_stack_id = f"undo_{sender_id}"
        
        # Get current stack or create new one
        undo_doc = await undo_stacks_col.find_one({'_id': undo_stack_id})
        if undo_doc:
            stack = Stack(undo_doc.get('stack', []))
        else:
            stack = Stack()
        
        stack.push(msg_id)
        
        # Update stack in database
        await undo_stacks_col.update_one(
            {'_id': undo_stack_id},
            {'$set': {'stack': stack.to_list()}},
            upsert=True
        )
        
        # 4. Forward message to ALL active participants
        # We broadcast to everyone in the chat except sender (sender gets confirmation separately)
        # But actually sender might want the 'message' event too to append to their local list easily? 
        # Usually sender appends optimistically or via 'message_sent' conf. 
        # Let's send to all other participants.
        
        # If recipient_id was passed explicitly (legacy/Direct), use that too
        target_users = set(participants)
        if recipient_id:
            target_users.add(recipient_id)
            
        for user_id in target_users:
            if user_id == sender_id:
                continue # Skip sender
                
            if user_id in active_connections:
                try:
                    await active_connections[user_id].send_json({
                        'type': 'message',
                        'message_id': msg_id,
                        'chat_id': chat_id,
                        'sender_id': sender_id,
                        'text': text,
                        'created_at': message_doc['created_at'].isoformat()
                    })
                except Exception as e:
                    print(f"Failed to forward to {user_id}: {e}")
        
        # Also send confirmation back to sender
        if sender_id in active_connections:
            sender_ws = active_connections[sender_id]
            try:
                await sender_ws.send_json({
                    'type': 'message_sent',
                    'message_id': msg_id,
                    'chat_id': chat_id,
                    'text': text,
                    'created_at': message_doc['created_at'].isoformat()
                })
            except Exception as e:
                print(f"Failed to send confirmation to {sender_id}: {e}")
        
        print(f"Message {msg_id} processed successfully")
        
    except Exception as e:
        print(f"Error handling message task: {e}")
        raise
