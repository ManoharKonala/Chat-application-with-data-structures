"""
Database connection and collection accessors for MongoDB.
"""
from motor.motor_asyncio import AsyncIOMotorClient
from typing import Optional
import os
from dotenv import load_dotenv

load_dotenv()

# MongoDB configuration
MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")
DATABASE_NAME = os.getenv("DATABASE_NAME", "chat_db")

# Global client instance
_client: Optional[AsyncIOMotorClient] = None


async def connect_db():
    """Connect to MongoDB."""
    global _client
    try:
        _client = AsyncIOMotorClient(
            MONGO_URL,
            serverSelectionTimeoutMS=10000,  # 10 second timeout for cloud
            connectTimeoutMS=10000
        )
        # Verify connection
        await _client.admin.command('ping')
        print(f"Connected to MongoDB at {MONGO_URL.split('@')[-1] if '@' in MONGO_URL else 'localhost'}")
    except Exception as e:
        print(f"Failed to connect to MongoDB: {e}")
        raise


async def close_db():
    """Close MongoDB connection."""
    global _client
    if _client:
        _client.close()
        print("MongoDB connection closed")


def get_database():
    """Get database instance."""
    if _client is None:
        raise RuntimeError("Database not connected. Call connect_db() first.")
    return _client[DATABASE_NAME]


def get_messages_collection():
    """Get messages collection."""
    db = get_database()
    return db["messages"]


def get_chats_collection():
    """Get chats collection (stores ordered message ids and markers)."""
    db = get_database()
    return db["chats"]


def get_users_collection():
    """Get users collection (stores user status)."""
    db = get_database()
    return db["users"]


def get_undo_stacks_collection():
    """Get undo_stacks collection (stores per-user undo stacks)."""
    db = get_database()
    return db["undo_stacks"]
