import requests
import time
import json
import asyncio
import websockets

BASE_URL = "http://localhost:8000"
WS_URL = "ws://localhost:8000/ws"

async def simulate():
    print("--- 1. Testing Signup ---")
    user1 = {"username": "alice_test", "password": "password123", "display_name": "Alice"}
    user2 = {"username": "bob_test", "password": "password123", "display_name": "Bob"}
    
    r1 = requests.post(f"{BASE_URL}/auth/signup", json=user1)
    if r1.status_code == 200:
        print("Signup Alice:", r1.json())
    else:
        print("Signup Alice Failed:", r1.text)
        # Try login if already exists
        r1 = requests.post(f"{BASE_URL}/auth/login", json={"username": "alice_test", "password": "password123"})
        print("Login Alice:", r1.json())
        
    r2 = requests.post(f"{BASE_URL}/auth/signup", json=user2)
    if r2.status_code == 200:
        print("Signup Bob:", r2.json())
    else:
        print("Signup Bob Failed:", r2.text)
        r2 = requests.post(f"{BASE_URL}/auth/login", json={"username": "bob_test", "password": "password123"})
        print("Login Bob:", r2.json())

    print("\n--- 2. Creating Direct Chat ---")
    r_chat = requests.post(f"{BASE_URL}/chats/direct?user_id_1=alice_test&user_id_2=bob_test")
    if r_chat.status_code != 200:
        print("Failed to create chat:", r_chat.text)
        return
    
    chat_data = r_chat.json()
    print("Chat Data:", chat_data)
    chat_id = chat_data.get("chat_id")
    
    if not chat_id:
        print("No chat ID returned!")
        return

    print("\n--- 3. Testing WebSocket ---")
    # Connect as Alice and send a message
    try:
        async with websockets.connect(f"{WS_URL}/alice_test") as ws:
            print("Alice connected to WebSocket.")
            
            # Send message
            msg = {
                "chat_id": chat_id,
                "text": "Hello Bob! This is a test message from our new simulation script."
            }
            await ws.send(json.dumps(msg))
            print("Alice sent message:", msg)
            
            # Wait for any broadcast/response
            try:
                # We can wait briefly to see if we get a response
                response = await asyncio.wait_for(ws.recv(), timeout=2.0)
                print("Alice received via WS:", response)
            except asyncio.TimeoutError:
                print("No immediate response on WS. (This might be expected depending on broadcast behavior)")
    except Exception as e:
        print("WebSocket Error:", e)

    print("\n--- 4. Checking Chat History ---")
    time.sleep(1) # Give server a sec to save
    r_hist = requests.get(f"{BASE_URL}/chats/{chat_id}/history")
    print("Chat History:", json.dumps(r_hist.json(), indent=2))

if __name__ == "__main__":
    asyncio.run(simulate())
