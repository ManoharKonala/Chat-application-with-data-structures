const API_BASE = "http://localhost:8000";
const WS_BASE = "ws://localhost:8000";

let currentUser = null;
let currentDisplayName = null;
let currentChatId = null;
let ws = null;
let activeChats = [];
let currentChatType = 'direct';

// DOM Elements - initialized after page loads
let authScreen, mainApp, chatListDiv, messagesContainer;
let messageInput, chatHeaderName, chatArea, noChatSelected, undoToast;

// Initialize DOM elements when page loads
document.addEventListener('DOMContentLoaded', function () {
    authScreen = document.getElementById('auth-screen');
    mainApp = document.getElementById('main-app');
    chatListDiv = document.getElementById('chat-list');
    messagesContainer = document.getElementById('messages-container');
    messageInput = document.getElementById('message-input');
    chatHeaderName = document.getElementById('chat-header-name');
    chatArea = document.getElementById('chat-room');
    noChatSelected = document.getElementById('no-chat-selected');
    undoToast = document.getElementById('undo-toast');

    // Check if user is already logged in (from localStorage)
    const savedUser = localStorage.getItem('chatapp_user');
    if (savedUser) {
        const userData = JSON.parse(savedUser);
        currentUser = userData.user_id;
        currentDisplayName = userData.display_name;
        enterApp();
    }

    console.log('✅ Chat app loaded!');
});

// --- Auth Functions ---

function showLogin() {
    document.getElementById('login-form').style.display = 'block';
    document.getElementById('signup-form').style.display = 'none';
    document.getElementById('auth-error').textContent = '';
}

function showSignup() {
    document.getElementById('login-form').style.display = 'none';
    document.getElementById('signup-form').style.display = 'block';
    document.getElementById('auth-error').textContent = '';
}

async function handleLogin() {
    const username = document.getElementById('login-username').value.trim();
    const password = document.getElementById('login-password').value;

    if (!username || !password) {
        showError('Please enter username and password');
        return;
    }

    try {
        const res = await fetch(`${API_BASE}/auth/login`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, password })
        });
        const data = await res.json();

        if (data.success) {
            currentUser = data.user_id;
            currentDisplayName = data.display_name;
            // Save to localStorage
            localStorage.setItem('chatapp_user', JSON.stringify({
                user_id: data.user_id,
                display_name: data.display_name
            }));
            enterApp();
        } else {
            showError(data.message);
        }
    } catch (e) {
        showError('Connection error. Please try again.');
        console.error(e);
    }
}

async function handleSignup() {
    const username = document.getElementById('signup-username').value.trim();
    const displayName = document.getElementById('signup-display-name').value.trim();
    const password = document.getElementById('signup-password').value;

    if (!username || !password) {
        showError('Please enter username and password');
        return;
    }

    if (username.length < 3) {
        showError('Username must be at least 3 characters');
        return;
    }

    if (password.length < 4) {
        showError('Password must be at least 4 characters');
        return;
    }

    try {
        const res = await fetch(`${API_BASE}/auth/signup`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                username,
                password,
                display_name: displayName || null
            })
        });
        const data = await res.json();

        if (data.success) {
            currentUser = data.user_id;
            currentDisplayName = data.display_name;
            // Save to localStorage
            localStorage.setItem('chatapp_user', JSON.stringify({
                user_id: data.user_id,
                display_name: data.display_name
            }));
            enterApp();
        } else {
            showError(data.message);
        }
    } catch (e) {
        showError('Connection error. Please try again.');
        console.error(e);
    }
}

function showError(msg) {
    document.getElementById('auth-error').textContent = msg;
}

function logout() {
    localStorage.removeItem('chatapp_user');
    currentUser = null;
    currentDisplayName = null;
    if (ws) ws.close();

    authScreen.style.display = 'flex';
    mainApp.style.display = 'none';

    // Clear inputs
    document.getElementById('login-username').value = '';
    document.getElementById('login-password').value = '';
    showLogin();
}

function enterApp() {
    authScreen.style.display = 'none';
    mainApp.style.display = 'flex';

    document.getElementById('current-user-display').textContent = currentDisplayName || currentUser;

    connectWebSocket();
    loadUserChats();
}

// --- WebSocket ---

function connectWebSocket() {
    ws = new WebSocket(`${WS_BASE}/ws?user_id=${currentUser}`);

    ws.onopen = () => console.log("Connected to WS");

    ws.onmessage = (event) => {
        const msg = JSON.parse(event.data);
        handleIncomingMessage(msg);
    };

    ws.onclose = () => {
        console.log("WS Disconnected, retrying...");
        if (currentUser) {
            setTimeout(connectWebSocket, 3000);
        }
    };
}

// --- Data Loading ---

async function loadUserChats() {
    try {
        const response = await fetch(`${API_BASE}/users/${currentUser}/chats`);
        const chats = await response.json();
        activeChats = chats;
        renderChatList(chats);
    } catch (e) {
        console.error("Failed to load chats", e);
    }
}

async function loadGlobalUsers() {
    try {
        const response = await fetch(`${API_BASE}/users`);
        return await response.json();
    } catch (e) {
        return [];
    }
}

async function loadChatHistory(chatId) {
    try {
        const response = await fetch(`${API_BASE}/chats/${chatId}/history?limit=100`);
        const history = await response.json();
        renderMessages(history);
    } catch (e) {
        console.error("Failed to load history", e);
    }
}

// --- Rendering ---

function renderChatList(chats) {
    chatListDiv.innerHTML = "";

    if (chats.length === 0) {
        chatListDiv.innerHTML = "<div style='padding:20px; text-align:center; color:#888;'>No chats yet. Click the icons above to start one!</div>";
        return;
    }

    chats.forEach(chat => {
        const div = document.createElement('div');
        div.className = `chat-item ${currentChatId === chat.id ? 'active' : ''}`;
        div.onclick = () => selectChat(chat);

        let displayName = chat.name;
        if (chat.type === 'direct') {
            const other = chat.participants.find(p => p !== currentUser) || "Unknown";
            displayName = other;
        }

        const avatarInitial = displayName.charAt(0).toUpperCase();

        div.innerHTML = `
            <div class="avatar">${avatarInitial}</div>
            <div class="chat-item-info">
                <div class="chat-item-header">
                    <span class="chat-name">${displayName}</span>
                    <span class="chat-date">Today</span> 
                </div>
                <div class="chat-last-message">Tap to view messages</div>
            </div>
        `;
        chatListDiv.appendChild(div);
    });
}

function renderMessages(messages) {
    messagesContainer.innerHTML = "";

    messages.forEach(item => {
        if (item.type === 'message') {
            const data = item.data;
            const isMe = data.sender_id === currentUser;
            const time = new Date(data.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

            const div = document.createElement('div');
            div.className = `message-bubble ${isMe ? 'sent' : 'received'}`;

            let content = "";
            // Always show sender name for clarity
            if (isMe) {
                content += `<div class="message-sender-name" style="color: #a8dadc;">You</div>`;
            } else {
                content += `<div class="message-sender-name">${data.sender_id}</div>`;
            }
            content += `<div class="message-text">${data.text}</div>`;
            content += `<div class="message-time">${time}</div>`;

            div.innerHTML = content;
            messagesContainer.appendChild(div);
        } else if (item.type === 'marker') {
            const div = document.createElement('div');
            div.className = 'date-marker';
            div.textContent = item.data.label;
            messagesContainer.appendChild(div);
        }
    });

    scrollToBottom();
}

function selectChat(chat) {
    currentChatId = chat.id;
    currentChatType = chat.type;

    renderChatList(activeChats);

    noChatSelected.style.display = 'none';
    chatArea.style.display = 'flex';

    let displayName = chat.name;
    if (chat.type === 'direct') {
        const other = chat.participants.find(p => p !== currentUser) || "Unknown";
        displayName = other;
    }
    chatHeaderName.textContent = displayName;

    loadChatHistory(chat.id);
}

function scrollToBottom() {
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
}

// --- Messaging ---

function handleIncomingMessage(msg) {
    if (msg.type === 'message_sent') {
        if (currentChatId === msg.chat_id) {
            const time = new Date(msg.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
            const div = document.createElement('div');
            div.className = `message-bubble sent`;
            div.innerHTML = `<div class="message-sender-name" style="color: #a8dadc;">You</div><div class="message-text">${msg.text}</div><div class="message-time">${time}</div>`;
            messagesContainer.appendChild(div);
            scrollToBottom();
        }
    } else if (msg.type === 'message') {
        if (currentChatId === msg.chat_id) {
            const isMe = msg.sender_id === currentUser;
            if (!isMe) {
                const time = new Date(msg.created_at || Date.now()).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
                const div = document.createElement('div');
                div.className = `message-bubble received`;
                let content = `<div class="message-sender-name">${msg.sender_id}</div>`;
                content += `<div class="message-text">${msg.text}</div><div class="message-time">${time}</div>`;
                div.innerHTML = content;
                messagesContainer.appendChild(div);
                scrollToBottom();
            }
        }
        const exists = activeChats.some(c => c.id === msg.chat_id);
        if (!exists) loadUserChats();
    } else if (msg.type === 'message_deleted') {
        if (currentChatId === msg.chat_id) loadChatHistory(currentChatId);
    }
}

function sendMessage() {
    const text = messageInput.value.trim();
    if (!text || !currentChatId) return;

    ws.send(JSON.stringify({
        chat_id: currentChatId,
        text: text
    }));

    messageInput.value = "";
    showUndoToast();
}

function handleKeyPress(e) {
    if (e.key === 'Enter') sendMessage();
}

function showUndoToast() {
    undoToast.className = "toast show";
    setTimeout(() => { undoToast.className = undoToast.className.replace("show", ""); }, 5000);
}

async function undoLastMessage() {
    if (!currentChatId) return;
    try {
        const res = await fetch(`${API_BASE}/chats/${currentChatId}/undo?user_id=${currentUser}`, { method: 'POST' });
        const data = await res.json();
        if (data.success) {
            console.log("Undone");
        } else {
            alert("Nothing to undo!");
        }
    } catch (e) {
        alert("Undo failed");
    }
}

// --- Modals ---

function openModal(id) {
    document.getElementById(id).style.display = 'block';
}

function closeModal(id) {
    document.getElementById(id).style.display = 'none';
}

async function showUserListModal() {
    openModal('user-list-modal');
    const container = document.getElementById('global-user-list');
    container.innerHTML = "Loading...";

    const users = await loadGlobalUsers();
    container.innerHTML = "";

    if (users.length === 0) {
        container.innerHTML = "<div style='padding:20px; text-align:center;'>No other users yet. Invite someone to sign up!</div>";
        return;
    }

    users.forEach(u => {
        if (u.user_id === currentUser) return;

        const div = document.createElement('div');
        div.className = 'user-item';
        div.innerHTML = `<div class="avatar">${u.user_id[0].toUpperCase()}</div> <span>${u.user_id}</span>`;
        div.onclick = () => createDirectChat(u.user_id);
        container.appendChild(div);
    });

    if (container.children.length === 0) {
        container.innerHTML = "<div style='padding:20px; text-align:center;'>No other users to chat with yet.</div>";
    }
}

async function createDirectChat(otherId) {
    const res = await fetch(`${API_BASE}/chats/direct?user_id_1=${currentUser}&user_id_2=${otherId}`, { method: 'POST' });
    const data = await res.json();

    if (data.success) {
        closeModal('user-list-modal');
        await loadUserChats();
        const chat = activeChats.find(c => c.id === data.chat_id);
        if (chat) selectChat(chat);
    }
}

async function showCreateGroupModal() {
    openModal('create-group-modal');
    const container = document.getElementById('group-user-list');
    container.innerHTML = "Loading...";

    const users = await loadGlobalUsers();
    container.innerHTML = "";

    users.forEach(u => {
        if (u.user_id === currentUser) return;

        const div = document.createElement('div');
        div.style.padding = "5px";
        div.innerHTML = `
            <label style="display:flex; align-items:center; gap:10px; cursor:pointer;">
                <input type="checkbox" value="${u.user_id}" class="group-participant-check">
                <div class="avatar" style="width:30px;height:30px;font-size:0.8rem">${u.user_id[0].toUpperCase()}</div>
                ${u.user_id}
            </label>
        `;
        container.appendChild(div);
    });

    if (container.children.length === 0) {
        container.innerHTML = "<div style='padding:10px;'>No other users to add. Invite someone to sign up!</div>";
    }
}

async function createGroup() {
    const name = document.getElementById('group-name-input').value;
    if (!name) return alert("Enter group name");

    const checkboxes = document.querySelectorAll('.group-participant-check:checked');
    const participants = Array.from(checkboxes).map(cb => cb.value);

    if (participants.length === 0) return alert("Select at least one participant");

    const res = await fetch(`${API_BASE}/chats/group?creator_id=${currentUser}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, participants })
    });
    const data = await res.json();

    if (data.success) {
        closeModal('create-group-modal');
        document.getElementById('group-name-input').value = '';
        await loadUserChats();
        const chat = activeChats.find(c => c.id === data.chat_id);
        if (chat) selectChat(chat);
    }
}

// Close modal on outside click
window.onclick = function (event) {
    if (event.target.classList.contains('modal')) {
        event.target.style.display = "none";
    }
}
