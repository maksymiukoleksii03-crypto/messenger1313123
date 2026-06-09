import json
import os
import webbrowser
from typing import Dict, List, Optional, Any
from threading import Timer
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
import uvicorn

app = FastAPI(title="Nirogram Ultimate Space Messenger", version="4.1.0")


# --- СЕРВЕРНАЯ БАЗА ДАННЫХ И СЕССИИ (ТЕПЕРЬ БЕЗ СОХРАНЕНИЯ ОФФЛАЙНОВ) ---

class UniverseDB:
    def __init__(self):
        # Храним данные ТОЛЬКО активных пользователей в сети
        self.registered_users: Dict[str, Dict[str, str]] = {
            "QuantumBot": {"color": "#00ffff", "status": "online", "custom_status": "online"}
        }
        # Только активные вебсокет-соединения
        self.active_connections: Dict[str, WebSocket] = {}
        # Глобальный лог суперканала
        self.global_history: List[Dict[str, Any]] = []
        # Личные зашифрованные архивы переписок
        self.private_history: Dict[str, List[Dict[str, Any]]] = {}

    def register_or_get(self, username: str) -> Dict[str, str]:
        if username not in self.registered_users:
            import random
            neon_colors = ["#00ffff", "#ff00ff", "#00ff00", "#ff007f", "#38bdf8", "#a8ff78", "#f59e0b"]
            self.registered_users[username] = {
                "color": random.choice(neon_colors),
                "status": "online",
                "custom_status": "online"
            }
        else:
            self.registered_users[username]["status"] = "online"
            if "custom_status" not in self.registered_users[username]:
                self.registered_users[username]["custom_status"] = "online"
        return self.registered_users[username]

    async def connect(self, websocket: WebSocket, username: str):
        await websocket.accept()
        self.active_connections[username] = websocket
        self.register_or_get(username)

        # Выгружаем историю глобального потока
        for msg in self.global_history:
            try:
                await websocket.send_text(json.dumps(msg))
            except Exception:
                pass

        await self.broadcast_system_data()

    def disconnect(self, username: str):
        """ПОЛНОЕ УДАЛЕНИЕ: Очищаем пользователя при выходе, чтобы список был чистым"""
        if username in self.active_connections:
            del self.active_connections[username]
        if username in self.registered_users:
            del self.registered_users[username]  # Полностью стираем сущность из памяти

    async def update_custom_status(self, username: str, status: str):
        if username in self.registered_users:
            self.registered_users[username]["custom_status"] = status
            await self.broadcast_system_data()

    async def broadcast_system_data(self):
        """Отправка списка — теперь сюда попадают ТОЛЬКО те, кто реально в сети"""
        users_list = [
            {
                "username": uname,
                "color": info["color"],
                "status": "online",
                "custom_status": info.get("custom_status", "online")
            }
            for uname, info in self.registered_users.items()
        ]
        payload = {"type": "sync_universe_users", "users": users_list}
        await self.broadcast_raw(json.dumps(payload))

    async def send_private_payload(self, sender: str, target: str, packet: Dict[str, Any]):
        chat_key = ":".join(sorted([sender, target]))
        if chat_key not in self.private_history:
            self.private_history[chat_key] = []
        self.private_history[chat_key].append(packet)

        raw_text = json.dumps(packet)
        if target in self.active_connections:
            await self.active_connections[target].send_text(raw_text)
        if sender in self.active_connections:
            await self.active_connections[sender].send_text(raw_text)

    async def send_history_request(self, username: str, target: str):
        chat_key = ":".join(sorted([username, target]))
        history = self.private_history.get(chat_key, [])
        payload = {"type": "private_history_response", "target": target, "messages": history}
        if username in self.active_connections:
            await self.active_connections[username].send_text(json.dumps(payload))

    async def send_personal_message(self, message: str, to_client_id: str):
        if to_client_id in self.active_connections:
            try:
                await self.active_connections[to_client_id].send_text(message)
            except Exception:
                pass

    async def broadcast_global_chat(self, message_packet: Dict[str, Any]):
        self.global_history.append(message_packet)
        if len(self.global_history) > 80:
            self.global_history.pop(0)
        await self.broadcast_raw(json.dumps(message_packet))

    async def broadcast_raw(self, raw_text: str):
        for conn in list(self.active_connections.values()):
            try:
                await conn.send_text(raw_text)
            except Exception:
                pass


db = UniverseDB()

# --- ШАБЛОН ИНТЕРФЕЙСА (С АДАПТИВНОЙ ВЕРСТКОЙ ПОД МОБИЛКИ И ПК) ---

html_layout = """
<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Nirogram Space Messenger</title>
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
    <style>
        :root {
            --bg-gradient: linear-gradient(135deg, #0b0f19, #111827, #1e1b4b);
            --sidebar-bg: rgba(17, 24, 39, 0.75);
            --content-bg: rgba(31, 41, 55, 0.4);
            --panel-bg: rgba(255, 255, 255, 0.03);
            --border-color: rgba(255, 255, 255, 0.08);
            --text-main: #f3f4f6;
            --text-muted: #9ca3af;
            --accent-color: #38bdf8;
            --accent-gradient: linear-gradient(135deg, #38bdf8, #3b82f6);
            --msg-my: linear-gradient(135deg, #1d4ed8, #1e40af);
            --msg-other: rgba(255, 255, 255, 0.06);
            --success: #10b981;
            --danger: #ef4444;
            --warning: #f59e0b;
        }

        .theme-cyberpunk {
            --bg-gradient: linear-gradient(135deg, #000000, #140026, #001122);
            --sidebar-bg: rgba(6, 6, 12, 0.9);
            --content-bg: rgba(12, 0, 24, 0.6);
            --accent-color: #ff007f;
            --accent-gradient: linear-gradient(135deg, #ff007f, #9900ff);
            --msg-my: linear-gradient(135deg, #9900ff, #ff007f);
            --text-main: #00ffff;
            --text-muted: #ff00ff;
            --border-color: #ff007f;
        }

        .theme-mint {
            --bg-gradient: linear-gradient(135deg, #064e3b, #022c22, #111827);
            --sidebar-bg: rgba(2, 44, 34, 0.85);
            --content-bg: rgba(6, 78, 59, 0.35);
            --accent-color: #34d399;
            --accent-gradient: linear-gradient(135deg, #34d399, #059669);
            --msg-my: linear-gradient(135deg, #047857, #065f46);
            --text-main: #ecfdf5;
            --text-muted: #a7f3d0;
            --border-color: rgba(52, 211, 153, 0.2);
        }

        * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; }

        body {
            background: var(--bg-gradient);
            height: 100vh;
            display: flex;
            justify-content: center;
            align-items: center;
            color: var(--text-main);
            overflow: hidden;
            transition: background 0.5s ease;
        }

        #auth-screen {
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            background: rgba(17, 24, 39, 0.6);
            backdrop-filter: blur(25px);
            border: 1px solid var(--border-color);
            padding: 40px;
            border-radius: 24px;
            box-shadow: 0 20px 50px rgba(0,0,0,0.5);
            width: 420px;
            text-align: center;
            z-index: 1000;
        }

        #chat-app {
            display: none;
            width: 100%;
            max-width: 1180px;
            height: 100vh;
            max-height: 760px;
            background: rgba(17, 24, 39, 0.35);
            backdrop-filter: blur(20px);
            -webkit-backdrop-filter: blur(20px);
            border-radius: 0;
            box-shadow: 0 20px 60px rgba(0,0,0,0.6);
            border: 1px solid var(--border-color);
            overflow: hidden;
            position: relative;
        }

        @media (min-width: 769px) {
            #chat-app {
                border-radius: 24px;
                height: 760px;
            }
        }

        .brand-header {
            padding: 20px 20px 15px 25px;
            display: flex;
            align-items: center;
            gap: 12px;
            border-bottom: 1px solid var(--border-color);
        }
        .brand-logo-icon {
            font-size: 1.5rem;
            background: var(--accent-gradient);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            filter: drop-shadow(0 0 8px var(--accent-color));
            animation: pulseGlow 2s infinite ease-in-out;
        }
        .brand-title {
            font-size: 1.6rem;
            font-weight: 800;
            letter-spacing: 2px;
            background: linear-gradient(90deg, #fff, var(--accent-color), #fff);
            background-size: 200% auto;
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            animation: shineText 4s linear infinite;
            text-transform: uppercase;
        }
        @keyframes pulseGlow {
            0%, 100% { filter: drop-shadow(0 0 4px var(--accent-color)); opacity: 0.9; }
            50% { filter: drop-shadow(0 0 12px var(--accent-color)); opacity: 1; }
        }
        @keyframes shineText { to { background-position: 200% center; } }

        .sidebar {
            width: 100%;
            flex-shrink: 0;
            background: var(--sidebar-bg);
            border-right: 1px solid var(--border-color);
            display: flex;
            flex-direction: column;
            padding: 0 0 20px 0;
            transition: transform 0.3s ease;
        }
        .sidebar h3 { padding: 15px 20px 5px 20px; font-weight: 600; font-size: 0.85rem; color: var(--text-muted); letter-spacing: 0.05em; }

        .profile-box {
            margin: 15px 20px;
            background: var(--panel-bg); border: 1px solid var(--border-color);
            padding: 14px; border-radius: 16px; display: flex; align-items: center; gap: 12px;
        }
        .avatar-circle {
            width: 42px;
            height: 42px; border-radius: 50%; display: flex; align-items: center; justify-content: center; 
            font-weight: bold; color: white; box-shadow: 0 4px 10px rgba(0,0,0,0.3);
            position: relative; flex-shrink: 0;
        }
        .user-status-dot { position: absolute; bottom: 1px; right: 1px; width: 10px; height: 10px; border-radius: 50%; border: 2px solid #111827; }

        .menu-list { display: flex; flex-direction: column; gap: 4px; padding: 0 12px; margin-top: 5px; }
        .menu-item {
            display: flex;
            align-items: center; gap: 12px; padding: 11px 16px;
            border-radius: 10px; cursor: pointer; font-size: 0.95rem; color: var(--text-muted); transition: all 0.2s;
        }
        .menu-item:hover { background: rgba(255,255,255,0.02); color: var(--text-main); }
        .menu-item.active { background: var(--accent-gradient); color: white; font-weight: 600; box-shadow: 0 4px 12px rgba(56, 189, 248, 0.25); }

        .search-box { padding: 10px 20px; }
        .search-input {
            width: 100%;
            padding: 10px 14px; background: rgba(0,0,0,0.2); border: 1px solid var(--border-color);
            border-radius: 10px; color: white; outline: none; font-size: 0.85rem; transition: border 0.2s;
        }
        .search-input:focus { border-color: var(--accent-color); }

        .user-scroll-list { flex-grow: 1; overflow-y: auto; padding: 0 12px; display: flex; flex-direction: column; gap: 4px; }
        .user-scroll-list::-webkit-scrollbar { width: 4px; }
        .user-scroll-list::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.05); border-radius: 4px; }

        .user-item { display: flex; align-items: center; gap: 12px; padding: 10px 14px; border-radius: 10px; cursor: pointer; transition: all 0.2s; }
        .user-item:hover { background: rgba(255,255,255,0.03); }
        .user-item.active-chat { background: rgba(56, 189, 248, 0.08); border: 1px solid rgba(56, 189, 248, 0.15); }
        .user-item .online-dot { width: 8px; height: 8px; border-radius: 50%; margin-left: auto; box-shadow: 0 0 8px currentcolor; }

        .content-area { width: 100%; flex-shrink: 0; display: flex; flex-direction: column; background: var(--content-bg); position: relative; transition: transform 0.3s ease; }
        .tab-content { display: none; flex-direction: column; height: 100%; width: 100%; padding: 25px; overflow-y: auto; }
        .tab-content.active { display: flex; }

        .content-header { font-size: 1.3rem; font-weight: 700; color: var(--text-main); margin-bottom: 20px; border-bottom: 1px solid var(--border-color); padding-bottom: 12px; }

        #chat-tab { padding: 0; overflow: hidden; }
        .chat-header-bar { padding: 20px 25px; background: rgba(17, 24, 39, 0.2); font-weight: 600; border-bottom: 1px solid var(--border-color); display: flex; justify-content: space-between; align-items: center; }
        #messages { flex-grow: 1; padding: 25px; overflow-y: auto; display: flex; flex-direction: column; gap: 14px; }
        #messages::-webkit-scrollbar { width: 6px; }
        #messages::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.08); border-radius: 10px; }

        .msg { max-width: 70%; padding: 12px 16px; border-radius: 16px; font-size: 0.95rem; display: flex; flex-direction: column; position: relative; animation: fadeInMsg 0.25s ease-out; word-break: break-word; }
        @keyframes fadeInMsg { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: translateY(0); } }

        .system-msg { align-self: center; background: rgba(255,255,255,0.04); color: var(--text-muted); font-size: 0.8rem; border-radius: 20px; padding: 5px 14px; border: 1px solid var(--border-color); }
        .my-msg { align-self: flex-end; background: var(--msg-my); color: white; border-bottom-right-radius: 2px; box-shadow: 0 4px 12px rgba(29, 78, 216, 0.2); }
        .other-msg { align-self: flex-start; background: var(--msg-other); color: var(--text-main); border-bottom-left-radius: 2px; border: 1px solid var(--border-color); }

        .private-badge { font-size: 0.65rem; background: var(--danger); color: white; padding: 2px 6px; border-radius: 6px; margin-left: 8px; font-weight: bold; text-transform: uppercase; }
        .msg-author { font-size: 0.75rem; color: #38bdf8; margin-bottom: 4px; font-weight: 600; display: flex; align-items: center; gap: 6px; }
        .my-msg .msg-author { color: #a5f3fc; }
        .msg-time { font-size: 0.65rem; color: rgba(255,255,255,0.4); margin-top: 4px; text-align: right; }

        .media-preview { max-width: 100%; max-height: 240px; border-radius: 10px; margin-top: 6px; border: 1px solid rgba(255,255,255,0.1); cursor: pointer; }
        .file-box { display: flex; align-items: center; gap: 10px; background: rgba(0,0,0,0.2); padding: 8px 12px; border-radius: 8px; margin-top: 6px; border: 1px solid var(--border-color); }
        .file-box a { color: var(--accent-color); text-decoration: none; font-size: 0.85rem; font-weight: 600; }
        .file-box a:hover { text-decoration: underline; }

        #typing-status { padding: 4px 25px; height: 22px; font-size: 0.8rem; color: var(--text-muted); font-style: italic; }

        .input-area { padding: 20px 25px 25px 25px; background: rgba(17, 24, 39, 0.15); display: flex; gap: 10px; border-top: 1px solid var(--border-color); align-items: center; position: relative; }
        .input-area input[type="text"] { flex-grow: 1; padding: 13px 16px; background: rgba(0,0,0,0.25); border: 1px solid var(--border-color); border-radius: 12px; color: white; outline: none; font-size: 0.95rem; }

        .icon-btn { background: var(--panel-bg); border: 1px solid var(--border-color); color: var(--text-muted); width: 44px; height: 44px; border-radius: 12px; cursor: pointer; display: flex; align-items: center; justify-content: center; font-size: 1.1rem; transition: all 0.2s; }
        .icon-btn:hover { color: var(--text-main); background: rgba(255,255,255,0.06); }
        .icon-btn.recording { background: var(--danger); color: white; animation: pulseRecord 1.2s infinite; }
        @keyframes pulseRecord { 0%, 100% { opacity: 1; } 50% { opacity: 0.5; } }

        .btn-send { padding: 12px 22px; background: var(--accent-gradient); color: white; border: none; border-radius: 12px; font-weight: 600; cursor: pointer; display: flex; align-items: center; gap: 8px; }

        .setting-card { background: var(--panel-bg); border: 1px solid var(--border-color); padding: 20px; border-radius: 16px; margin-bottom: 15px; }
        .setting-card label { display: block; font-size: 0.85rem; color: var(--text-muted); margin-bottom: 8px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; }
        .input-field { width: 100%; padding: 12px 16px; background: rgba(0,0,0,0.2); border: 1px solid var(--border-color); border-radius: 12px; color: white; outline: none; font-size: 0.95rem; margin-bottom: 12px; }
        .btn-save { padding: 10px 20px; background: var(--accent-gradient); color: white; border: none; border-radius: 8px; cursor: pointer; font-weight: 600; }

        .color-pickers { display: flex; gap: 12px; margin-top: 6px; }
        .color-dot { width: 36px; height: 36px; border-radius: 10px; cursor: pointer; border: 2px solid transparent; transition: all 0.2s; }
        .color-dot.selected { border-color: white; transform: scale(1.08); }

        .notes-list { display: flex; flex-direction: column; gap: 10px; margin-top: 15px; }
        .note-item { background: rgba(255,255,255,0.02); border: 1px solid var(--border-color); padding: 14px; border-radius: 12px; position: relative; }
        .note-item .note-date { font-size: 0.7rem; color: var(--text-muted); margin-top: 6px; }
        .note-del { position: absolute; top: 14px; right: 14px; color: var(--text-muted); cursor: pointer; }
        .note-del:hover { color: var(--danger); }

        .call-container { display: flex; flex-direction: column; gap: 20px; align-items: center; justify-content: center; width: 100%; height: 100%; }
        .video-grid { display: flex; gap: 20px; width: 100%; justify-content: center; max-width: 800px; }
        .video-wrapper { position: relative; width: 48%; aspect-ratio: 4/3; background: #111827; border-radius: 16px; overflow: hidden; border: 1px solid var(--border-color); }
        video { width: 100%; height: 100%; object-fit: cover; background: #000; }
        .video-label { position: absolute; bottom: 12px; left: 12px; background: rgba(0,0,0,0.6); padding: 4px 10px; border-radius: 6px; font-size: 0.8rem; }
        .call-btn-circle { width: 56px; height: 56px; border-radius: 50%; border: none; color: white; font-size: 1.3rem; display: flex; align-items: center; justify-content: center; cursor: pointer; }
        .btn-start-call { background: var(--success); }
        .btn-end-call { background: var(--danger); display: none; }

        .incoming-call-modal {
            display: none; position: absolute; top: 25px; left: 50%; transform: translateX(-50%);
            background: rgba(17, 24, 39, 0.95); backdrop-filter: blur(12px); color: white; padding: 16px 26px;
            border-radius: 16px; z-index: 9999; align-items: center; gap: 20px; border: 1px solid var(--accent-color); box-shadow: 0 10px 40px rgba(0,0,0,0.5);
        }

        #drop-overlay { display: none; position: absolute; top:0; left:0; width:100%; height:100%; background: rgba(15, 23, 42, 0.8); backdrop-filter: blur(8px); z-index: 100; align-items: center; justify-content: center; flex-direction: column; gap: 15px; border: 2px dashed var(--accent-color); border-radius: 24px; }
        #drop-overlay i { font-size: 3.5rem; color: var(--accent-color); }

        /* --- МЕДИА-ЗАПРОСЫ ДЛЯ АВТОМАТИЧЕСКОЙ СМЕНЫ РЕЖИМА УСТРОЙСТВА --- */
        @media (max-width: 768px) {
            #chat-app {
                display: none; /* Контролируется через JS */
                flex-direction: row;
            }
            #chat-app.chat-view-active .sidebar {
                display: none !important;
            }
            #chat-app:not(.chat-view-active) .content-area {
                display: none !important;
            }
            #chat-app.chat-view-active .content-area {
                width: 100% !important;
                display: flex !important;
            }
            #auth-screen {
                width: 90%;
                padding: 25px 20px;
            }
            .msg {
                max-width: 85%;
            }
            #mobileBackBtn {
                display: block !important;
            }
            .video-grid {
                flex-direction: column;
                align-items: center;
                gap: 10px;
                padding: 0 10px;
            }
            .video-wrapper {
                width: 100%;
                max-width: 340px;
            }
        }

        @media (min-width: 769px) {
            #chat-app {
                display: none; /* Контролируется через JS */
                flex-direction: row;
            }
            .sidebar {
                width: 32% !important;
                display: flex !important;
            }
            .content-area {
                width: 68% !important;
                display: flex !important;
            }
            #mobileBackBtn {
                display: none !important;
            }
        }
    </style>
</head>
<body>

<div id="incomingCallModal" class="incoming-call-modal">
    <div style="display: flex; align-items: center; gap: 10px;">
        <i class="fa-solid fa-phone-volume" style="color: var(--accent-color); animation: pulseRecord 1s infinite;"></i>
        <div id="incomingCallText">Входящий квантовый вызов...</div>
    </div>
    <div style="display: flex; gap: 8px;">
        <button style="background: var(--success); color:white; padding:7px 14px; border:none; border-radius:8px; font-weight:600; cursor:pointer;" onclick="acceptCall()"><i class="fa-solid fa-phone"></i> Ответ</button>
        <button style="background: var(--danger); color:white; padding:7px 14px; border:none; border-radius:8px; font-weight:600; cursor:pointer;" onclick="declineCall()"><i class="fa-solid fa-phone-slash"></i> Сброс</button>
    </div>
</div>

<div id="auth-screen">
    <i class="fa-solid fa-user-astronaut" style="font-size: 3.2rem; color: var(--accent-color); margin-bottom: 15px;"></i>
    <h2 style="margin-bottom: 10px; letter-spacing: 1px;">Вход в Nirogram</h2>
    <p style="color: var(--text-muted); font-size: 0.85rem; margin-bottom: 25px;">Введите ваш постоянный сетевой никнейм. Профиль сохранится в общей базе ядра.</p>
    <input type="text" id="auth-username" class="input-field" style="text-align:center; font-size:1.1rem;" placeholder="@username" autocomplete="off">
    <button class="btn-save" style="width:100%; padding:12px; font-size:1rem;" onclick="loginToNetwork()">Установить соединение</button>
</div>

<div id="chat-app">
    <div class="sidebar">
        <div class="brand-header">
            <i class="fa-solid fa-user-astronaut brand-logo-icon"></i>
            <span class="brand-title">Nirogram</span>
        </div>

        <div class="profile-box">
            <div class="avatar-circle" id="user-avatar" style="background: var(--accent-gradient);">U<div class="user-status-dot" id="my-status-indicator" style="background: var(--success);"></div></div>
            <div style="overflow: hidden; flex-grow: 1;">
                <div id="user-name" style="font-weight: 600; color: #fff; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">@username</div>
                <select id="status-selector" onchange="updateMyStatus(this.value)" style="background:transparent; border:none; color:var(--text-muted); font-size:0.75rem; outline:none; cursor:pointer;">
                    <option value="online" style="background:#111827;">🟢 Сеть</option>
                    <option value="idle" style="background:#111827;">🟡 Отошел</option>
                    <option value="dnd" style="background:#111827;">🔴 Занят</option>
                </select>
            </div>
            <button style="background:rgba(239,68,68,0.15); border:1px solid var(--danger); color:var(--danger); padding:6px 10px; border-radius:8px; cursor:pointer; font-size:0.75rem;" onclick="location.reload()"><i class="fa-solid fa-arrow-right-from-bracket"></i> Выйти</button>
        </div>

        <div class="menu-list">
            <div class="menu-item active" id="menu-chat" onclick="switchTab('chat-tab', this)"><i class="fa-solid fa-comments"></i> Терминал чата</div>
            <div class="menu-item" id="menu-calls" onclick="switchTab('calls-tab', this)"><i class="fa-solid fa-video"></i> Видеосвязь RTC</div>
            <div class="menu-item" id="menu-settings" onclick="switchTab('settings-tab', this)"><i class="fa-solid fa-sliders"></i> Параметры ядра</div>
            <div class="menu-item" id="menu-favorites" onclick="switchTab('favorites-tab', this)"><i class="fa-solid fa-box-archive"></i> Архивы памяти</div>
        </div>

        <h3>СЕЙЧАС В СЕТИ</h3>
        <div class="search-box">
            <input type="text" class="search-input" id="searchUser" placeholder="Искать сущность в базе..." oninput="filterUsers()">
        </div>

        <div class="user-scroll-list">
            <div class="user-item active-chat" id="global-chat-item" onclick="openGlobalChat()">
                <div class="avatar-circle" style="width:34px; height:34px; background:linear-gradient(135deg, #f59e0b, #ea580c);"><i class="fa-solid fa-globe"></i></div>
                <div>
                    <div style="font-weight:500; font-size:0.9rem;">Общий суперканал</div>
                    <div style="font-size:0.75rem; color:var(--text-muted);">Публичный поток</div>
                </div>
            </div>
            <div id="usersOnlineList" style="display:flex; flex-direction:column; gap:4px;"></div>
        </div>
    </div>

    <div class="content-area" id="drop-zone">
        <div id="drop-overlay">
            <i class="fa-solid fa-cloud-arrow-up"></i>
            <p style="font-weight: 600; font-size: 1.1rem;">Перетащите файл для мгновенной отправки</p>
        </div>

        <div id="chat-tab" class="tab-content active">
            <div class="chat-header-bar">
                <div style="display: flex; align-items: center; gap: 12px;">
                    <button id="mobileBackBtn" style="display: none; background: transparent; border: none; color: var(--text-main); font-size: 1.2rem; cursor: pointer;" onclick="closeChatMobile()">
                        <i class="fa-solid fa-arrow-left"></i>
                    </button>
                    <span id="chatWithTitle" style="font-size: 1.05rem;">💬 Общий суперканал</span>
                </div>
                <button id="backToGlobalBtn" style="display:none; background:rgba(255,255,255,0.05); border:1px solid var(--border-color); color:white; padding:6px 12px; border-radius:8px; cursor:pointer; font-size:0.8rem;" onclick="openGlobalChat()"><i class="fa-solid fa-right-from-bracket"></i> Выйти</button>
            </div>

            <div id="messages"></div>
            <div id="typing-status"></div>

            <div class="input-area">
                <input type="file" id="file-input" style="display:none;" onchange="handleFileSelect(this)">
                <button class="icon-btn" title="Прикрепить файл" onclick="document.getElementById('file-input').click()"><i class="fa-solid fa-paperclip"></i></button>
                <button class="icon-btn" id="voice-btn" title="Записать голос" onclick="toggleVoiceRecord()"><i class="fa-solid fa-microphone"></i></button>

                <input type="text" id="messageText" placeholder="Введите шифровку..." autocomplete="off" oninput="sendTypingSignal()"/>
                <button class="btn-send" onclick="sendMessage()">Отправить <i class="fa-solid fa-paper-plane"></i></button>
            </div>
        </div>

        <div id="calls-tab" class="tab-content">
            <div class="chat-header-bar" style="padding: 10px 0; background: transparent; border: none;">
                <button id="mobileBackBtnCalls" style="display: none; background: transparent; border: none; color: var(--text-main); font-size: 1.2rem; cursor: pointer; margin-right: 10px;" onclick="closeChatMobile()">
                    <i class="fa-solid fa-arrow-left"></i>
                </button>
                <div class="content-header" style="margin: 0; border: none; padding: 0;">📞 Видеосвязь по протоколу WebRTC Mesh</div>
            </div>
            <div class="call-container">
                <div id="callStatus" style="font-weight:600; color:var(--accent-color); background:rgba(56,189,248,0.1); padding:6px 16px; border-radius:20px; font-size:0.85rem;"><i class="fa-solid fa-satellite-dish"></i> Модуль готов к инициации канала</div>
                <div class="video-grid">
                    <div class="video-wrapper">
                        <video id="localVideo" autoplay playsinline muted></video>
                        <div class="video-label"><i class="fa-solid fa-user"></i> Моя проекция</div>
                    </div>
                    <div class="video-wrapper">
                        <video id="remoteVideo" autoplay playsinline></video>
                        <div class="video-label"><i class="fa-solid fa-user-astronaut"></i> Удаленный terminal</div>
                    </div>
                </div>
                <div style="margin-top: 10px;">
                    <button id="startCallBtn" class="call-btn-circle btn-start-call" onclick="startCall()"><i class="fa-solid fa-phone"></i></button>
                    <button id="endCallBtn" class="call-btn-circle btn-end-call" onclick="endCallSignal()"><i class="fa-solid fa-phone-slash"></i></button>
                </div>
            </div>
        </div>

        <div id="settings-tab" class="tab-content">
            <div class="chat-header-bar" style="padding: 10px 0; background: transparent; border: none;">
                <button id="mobileBackBtnSettings" style="display: none; background: transparent; border: none; color: var(--text-main); font-size: 1.2rem; cursor: pointer; margin-right: 10px;" onclick="closeChatMobile()">
                    <i class="fa-solid fa-arrow-left"></i>
                </button>
                <div class="content-header" style="margin: 0; border: none; padding: 0;">⚙️ Параметры Визуализации Матрицы</div>
            </div>
            <div class="setting-card">
                <label>Тема оформления интерфейса</label>
                <div class="color-pickers">
                    <div class="color-dot selected" style="background: #0b0f19; border:1px solid rgba(255,255,255,0.2);" onclick="changeAppTheme('theme-default', this)"></div>
                    <div class="color-dot" style="background: #140026; border:1px solid #ff007f;" onclick="changeAppTheme('theme-cyberpunk', this)"></div>
                    <div class="color-dot" style="background: #022c22; border:1px solid #34d399;" onclick="changeAppTheme('theme-mint', this)"></div>
                </div>
            </div>
        </div>

        <div id="favorites-tab" class="tab-content">
            <div class="chat-header-bar" style="padding: 10px 0; background: transparent; border: none;">
                <button id="mobileBackBtnFav" style="display: none; background: transparent; border: none; color: var(--text-main); font-size: 1.2rem; cursor: pointer; margin-right: 10px;" onclick="closeChatMobile()">
                    <i class="fa-solid fa-arrow-left"></i>
                </button>
                <div class="content-header" style="margin: 0; border: none; padding: 0;">⭐ Archives Памяти (Локальные заметки)</div>
            </div>
            <div class="setting-card">
                <label>Добавить лог в личный репозиторий</label>
                <textarea id="note-textarea" class="input-field" rows="3" style="resize:none; background:rgba(0,0,0,0.3); font-family:inherit; color:white; padding:10px;" placeholder="Текст заметки..."></textarea>
                <button class="btn-save" onclick="saveNewNote()"><i class="fa-solid fa-plus"></i> Зафиксировать мысль</button>
            </div>
            <div id="notes-bucket" class="notes-list"></div>
        </div>
    </div>
</div>

<script>
    let myUsername = "";
    let activeChatTarget = "global";
    let allRegisteredUsers = [];
    let ws = null;
    let localHistoryCache = { global: [] };
    let typingTimeout = null;
    let isRecording = false;
    let mediaRecorder = null;
    let audioChunks = [];

    // Функции для адаптивного переключения экранов на мобилках
    function openChatMobile() {
        document.getElementById("chat-app").classList.add("chat-view-active");
    }

    function closeChatMobile() {
        document.getElementById("chat-app").classList.remove("chat-view-active");
    }

    function syncMobileBackButtons() {
        const showBtn = window.innerWidth <= 768;
        document.getElementById("mobileBackBtn").style.display = showBtn ? "block" : "none";
        document.getElementById("mobileBackBtnCalls").style.display = showBtn ? "block" : "none";
        document.getElementById("mobileBackBtnSettings").style.display = showBtn ? "block" : "none";
        document.getElementById("mobileBackBtnFav").style.display = showBtn ? "block" : "none";
    }
    window.addEventListener('resize', syncMobileBackButtons);

    function loginToNetwork() {
        const input = document.getElementById("auth-username");
        let name = input.value.trim().replace("@", "");
        if (!name) {
            alert("Введите никнейм!");
            return;
        }
        myUsername = name;
        document.getElementById("auth-screen").style.display = "none";
        document.getElementById("chat-app").style.display = "flex";
        document.getElementById("user-name").textContent = "@" + myUsername;
        document.getElementById("user-avatar").textContent = myUsername.charAt(0).toUpperCase();

        syncMobileBackButtons();

        const wsProtocol = window.location.protocol === "https:" ? "wss://" : "ws://";
        ws = new WebSocket(`${wsProtocol}${window.location.host}/ws/${myUsername}`);

        ws.onmessage = function(event) {
            const data = JSON.parse(event.data);
            if (data.type === "sync_universe_users") {
                allRegisteredUsers = data.users;
                renderUserList(allRegisteredUsers);
                return;
            }
            if (data.type === "private_history_response") {
                if (activeChatTarget === data.target) {
                    localHistoryCache[data.target] = data.messages;
                    displayMessages();
                }
                return;
            }
            if (data.type === "typing") {
                if (activeChatTarget !== "global" && data.sender === activeChatTarget) {
                    const typingBar = document.getElementById("typing-status");
                    typingBar.textContent = `@${data.sender} набирает сообщение...`;
                    clearTimeout(typingTimeout);
                    typingTimeout = setTimeout(() => { typingBar.textContent = ""; }, 2000);
                }
                return;
            }
            if (["offer", "answer", "candidate", "bye"].includes(data.type)) {
                if (data.type === "offer") {
                    pendingOffer = data.data;
                    callSenderId = data.sender;
                    document.getElementById("incomingCallText").textContent = `Входящий вызов от @${data.sender}`;
                    document.getElementById("incomingCallModal").style.display = "flex";
                } else if (data.type === "answer" && peerConnection) {
                    peerConnection.setRemoteDescription(new RTCSessionDescription(data.data));
                    document.getElementById("callStatus").innerHTML = "<i class='fa-solid fa-video'></i> Соединение установлено.";
                } else if (data.type === "candidate" && peerConnection) {
                    peerConnection.addIceCandidate(new RTCIceCandidate(data.data));
                } else if (data.type === "bye") {
                    document.getElementById("incomingCallModal").style.display = "none";
                    endCall();
                }
                return;
            }
            const isPrivate = (data.type === "private_msg");
            const chatKey = isPrivate ? (data.sender === myUsername ? data.target : data.sender) : "global";
            if (!localHistoryCache[chatKey]) localHistoryCache[chatKey] = [];
            localHistoryCache[chatKey].push(data);
            if (activeChatTarget === chatKey) {
                displayMessages();
            } else {
                const cell = document.getElementById(`user-item-${chatKey}`);
                if (cell) cell.style.background = "rgba(56, 189, 248, 0.15)";
            }
        };
    }

    function renderUserList(users) {
        const listContainer = document.getElementById("usersOnlineList");
        listContainer.innerHTML = "";
        users.forEach(user => {
            if (user.username === myUsername) return;
            const item = document.createElement("div");
            item.className = "user-item";
            item.id = `user-item-${user.username}`;
            if (activeChatTarget === user.username) item.classList.add("active-chat");

            item.onclick = () => openPrivateChat(user.username);

            let statusColor = "var(--success)";
            if (user.custom_status === "idle") statusColor = "var(--warning)";
            if (user.custom_status === "dnd") statusColor = "var(--danger)";

            item.innerHTML = `
                <div class="avatar-circle" style="width:34px; height:34px; background:${user.color};">${user.username.charAt(0).toUpperCase()}</div>
                <div style="overflow:hidden; flex-grow:1;">
                    <div style="font-weight:500; font-size:0.9rem; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">@${user.username}</div>
                    <div style="font-size:0.7rem; color:var(--text-muted);">${user.custom_status}</div>
                </div>
                <div class="online-dot" style="color:${statusColor}; background:${statusColor};"></div>
            `;
            listContainer.appendChild(item);
        });
    }

    function openGlobalChat() {
        activeChatTarget = "global";
        document.getElementById("chatWithTitle").textContent = "💬 Общий суперканал";
        document.getElementById("backToGlobalBtn").style.display = "none";

        document.querySelectorAll(".user-item").forEach(el => el.classList.remove("active-chat"));
        document.getElementById("global-chat-item").classList.add("active-chat");

        displayMessages();
        openChatMobile();
    }

    function openPrivateChat(username) {
        activeChatTarget = username;
        document.getElementById("chatWithTitle").innerHTML = `🔒 Диалог с @${username} <span class="private-badge">p2p</span>`;
        document.getElementById("backToGlobalBtn").style.display = "block";

        document.querySelectorAll(".user-item").forEach(el => el.classList.remove("active-chat"));
        const cell = document.getElementById(`user-item-${username}`);
        if (cell) {
            cell.classList.add("active-chat");
            cell.style.background = "";
        }

        if (!localHistoryCache[username]) {
            localHistoryCache[username] = [];
            if (ws && ws.readyState === WebSocket.OPEN) {
                ws.send(json_dumps_fixed({ type: "req_private_history", target: username }));
            }
        }
        displayMessages();
        openChatMobile();
    }

    function json_dumps_fixed(obj) {
        return JSON.stringify(obj);
    }

    function switchTab(tabId, menuItem) {
        document.querySelectorAll('.tab-content').forEach(tab => tab.classList.remove('active'));
        document.querySelectorAll('.menu-item').forEach(item => item.classList.remove('active'));

        document.getElementById(tabId).classList.add('active');
        menuItem.classList.add('active');

        openChatMobile();
    }

    function displayMessages() {
        const box = document.getElementById("messages");
        box.innerHTML = "";
        const list = localHistoryCache[activeChatTarget] || [];

        list.forEach(msg => {
            const row = document.createElement("div");
            if (msg.contentType === "system") {
                row.className = "system-msg";
                row.textContent = msg.text;
            } else {
                const isMe = (msg.sender === myUsername);
                row.className = `msg ${isMe ? 'my-msg' : 'other-msg'}`;

                let contentHtml = `<div class="msg-author" style="color:${msg.senderColor || '#38bdf8'}">${isMe ? 'Вы' : '@'+msg.sender}</div>`;

                if (msg.contentType === "text") {
                    contentHtml += `<div>${escapeHtml(msg.text)}</div>`;
                } else if (msg.contentType === "image") {
                    contentHtml += `<div><img src="${msg.mediaData}" class="media-preview" onclick="window.open(this.src)"></div>`;
                } else if (msg.contentType === "voice") {
                    contentHtml += `<div><audio src="${msg.mediaData}" controls style="max-width:100%; height:32px;"></audio></div>`;
                } else if (msg.contentType === "file") {
                    contentHtml += `
                        <div class="file-box">
                            <i class="fa-solid fa-file-shield" style="font-size:1.3rem; color:var(--accent-color)"></i>
                            <div style="overflow:hidden;">
                                <a href="${msg.mediaData}" download="${msg.fileName || 'file'}">${escapeHtml(msg.fileName || 'Скачать файл')}</a>
                            </div>
                        </div>`;
                }

                contentHtml += `<div class="msg-time">${msg.time || '00:00'}</div>`;
                row.innerHTML = contentHtml;
            }
            box.appendChild(row);
        });
        box.scrollTop = box.scrollHeight;
    }

    function escapeHtml(text) {
        if (!text) return "";
        return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    }

    function sendMessage() {
        const input = document.getElementById("messageText");
        const txt = input.value.trim();
        if (!txt) return;

        const now = new Date();
        const timeStr = now.getHours().toString().padStart(2, '0') + ":" + now.getMinutes().toString().padStart(2, '0');

        const packet = {
            type: activeChatTarget === "global" ? "global_msg" : "private_msg",
            contentType: "text",
            sender: myUsername,
            target: activeChatTarget,
            text: txt,
            time: timeStr
        };

        if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify(packet));
        }
        input.value = "";
    }

    document.getElementById("messageText")?.addEventListener("keydown", function(e) {
        if (e.key === "Enter") sendMessage();
    });

    function sendTypingSignal() {
        if (activeChatTarget === "global") return;
        if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: "typing", sender: myUsername, target: activeChatTarget }));
        }
    }

    function updateMyStatus(val) {
        const ind = document.getElementById("my-status-indicator");
        if (val === "online") ind.style.background = "var(--success)";
        if (val === "idle") ind.style.background = "var(--warning)";
        if (val === "dnd") ind.style.background = "var(--danger)";

        if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: "change_status", status: val }));
        }
    }

    function filterUsers() {
        const q = document.getElementById("searchUser").value.toLowerCase();
        renderUserList(allRegisteredUsers.filter(u => u.username.toLowerCase().includes(q)));
    }

    function changeAppTheme(themeName, element) {
        document.body.className = "";
        if (themeName !== 'theme-default') document.body.classList.add(themeName);
        document.querySelectorAll(".color-dot").forEach(d => d.classList.remove("selected"));
        element.classList.add("selected");
    }

    // ЛОКАЛЬНЫЕ ЗАМЕТКИ (АРХИВЫ ПАМЯТИ)
    window.addEventListener('DOMContentLoaded', () => {
        loadNotes();
        setupDragAndDrop();
    });

    function loadNotes() {
        const bucket = document.getElementById("notes-bucket");
        bucket.innerHTML = "";
        const list = JSON.parse(localStorage.getItem(`niro_notes_${myUsername}`) || "[]");
        list.forEach((n, idx) => {
            const card = document.createElement("div");
            card.className = "note-item";
            card.innerHTML = `
                <div>${escapeHtml(n.text)}</div>
                <div class="note-date"><i class="fa-solid fa-clock"></i> ${n.date}</div>
                <i class="fa-solid fa-trash-can note-del" onclick="deleteNote(${idx})"></i>
            `;
            bucket.appendChild(card);
        });
    }

    function saveNewNote() {
        const area = document.getElementById("note-textarea");
        const t = area.value.trim();
        if (!t) return;
        const list = JSON.parse(localStorage.getItem(`niro_notes_${myUsername}`) || "[]");
        list.unshift({ text: t, date: new Date().toLocaleString() });
        localStorage.setItem(`niro_notes_${myUsername}`, JSON.stringify(list));
        area.value = "";
        loadNotes();
    }

    function deleteNote(idx) {
        const list = JSON.parse(localStorage.getItem(`niro_notes_${myUsername}`) || "[]");
        list.splice(idx, 1);
        localStorage.setItem(`niro_notes_${myUsername}`, JSON.stringify(list));
        loadNotes();
    }

    // ОБРАБОТКА ФАЙЛОВ И МЕДИА
    function handleFileSelect(input) {
        if (input.files && input.files[0]) uploadFileProcess(input.files[0]);
    }

    function setupDragAndDrop() {
        const zone = document.getElementById("drop-zone");
        const overlay = document.getElementById("drop-overlay");
        window.addEventListener('dragover', (e) => { e.preventDefault(); overlay.style.display = "flex"; });
        overlay.addEventListener('dragleave', () => overlay.style.display = "none");
        window.addEventListener('drop', (e) => {
            e.preventDefault();
            overlay.style.display = "none";
            if (e.dataTransfer.files && e.dataTransfer.files[0]) {
                uploadFileProcess(e.dataTransfer.files[0]);
            }
        });
    }

    function uploadFileProcess(file) {
        const reader = new FileReader();
        let cType = "file";
        if (file.type.startsWith("image/")) cType = "image";

        reader.onload = function(e) {
            const now = new Date();
            const timeStr = now.getHours().toString().padStart(2, '0') + ":" + now.getMinutes().toString().padStart(2, '0');
            const pkt = {
                type: activeChatTarget === "global" ? "global_msg" : "private_msg",
                contentType: cType,
                sender: myUsername,
                target: activeChatTarget,
                mediaData: e.target.result,
                fileName: file.name,
                time: timeStr
            };
            if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(pkt));
        };
        reader.readAsDataURL(file);
    }

    // ГОЛОСОВЫЕ СООБЩЕНИЯ
    function toggleVoiceRecord() {
        const btn = document.getElementById("voice-btn");
        if (!isRecording) {
            navigator.mediaDevices.getUserMedia({ audio: true }).then(stream => {
                isRecording = true;
                btn.classList.add("recording");
                audioChunks = [];
                mediaRecorder = new MediaRecorder(stream);
                mediaRecorder.ondataavailable = e => audioChunks.push(e.data);
                mediaRecorder.onstop = () => {
                    const audioBlob = new Blob(audioChunks, { type: 'audio/webm' });
                    const r = new FileReader();
                    r.onload = function(e) {
                        const now = new Date();
                        const timeStr = now.getHours().toString().padStart(2, '0') + ":" + now.getMinutes().toString().padStart(2, '0');
                        const pkt = {
                            type: activeChatTarget === "global" ? "global_msg" : "private_msg",
                            contentType: "voice",
                            sender: myUsername,
                            target: activeChatTarget,
                            mediaData: e.target.result,
                            time: timeStr
                        };
                        if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(pkt));
                    };
                    r.readAsDataURL(audioBlob);
                    stream.getTracks().forEach(track => track.stop());
                };
                mediaRecorder.start();
            }).catch(() => alert("Микрофон недоступен."));
        } else {
            isRecording = false;
            btn.classList.remove("recording");
            if (mediaRecorder) mediaRecorder.stop();
        }
    }

    // КВАНТОВЫЙ WebRTC ОДНОРАНГОВЫЙ КАНАЛ СВЯЗИ
    let peerConnection = null;
    let pendingOffer = null;
    let callSenderId = null;
    const rtcConfig = { iceServers: [{ urls: 'stun:stun.l.google.com:19302' }] };

    function makeRtcPacket(type, data) {
        return JSON.stringify({ type: type, sender: myUsername, target: activeChatTarget, data: data });
    }

    function initRtcConnection() {
        peerConnection = new RTCPeerConnection(rtcConfig);
        peerConnection.onicecandidate = e => {
            if (e.candidate && ws) ws.send(makeRtcPacket("candidate", e.candidate));
        };
        peerConnection.ontrack = e => {
            document.getElementById("remoteVideo").srcObject = e.streams[0];
        };
        navigator.mediaDevices.getUserMedia({ video: true, audio: true }).then(stream => {
            document.getElementById("localVideo").srcObject = stream;
            stream.getTracks().forEach(track => peerConnection.addTrack(track, stream));
        }).catch(() => {
            document.getElementById("callStatus").textContent = "Ошибка доступа к камере/микрофону.";
        });
    }

    function startCall() {
        if (activeChatTarget === "global") { alert("Вызов невозможен внутри суперканала. Выберите сущность."); return; }
        initRtcConnection();
        document.getElementById("startCallBtn").style.display = "none";
        document.getElementById("endCallBtn").style.display = "flex";
        document.getElementById("callStatus").innerHTML = "<i class='fa-solid fa-spinner fa-spin'></i> Генерация луча вызова...";

        peerConnection.createOffer().then(offer => {
            return peerConnection.setLocalDescription(offer).then(() => {
                if (ws) ws.send(makeRtcPacket("offer", offer));
            });
        });
    }

    function acceptCall() {
        document.getElementById("incomingCallModal").style.display = "none";
        activeChatTarget = callSenderId;
        switchTab('calls-tab', document.getElementById('menu-calls'));
        initRtcConnection();
        document.getElementById("startCallBtn").style.display = "none";
        document.getElementById("endCallBtn").style.display = "flex";
        document.getElementById("callStatus").innerHTML = "<i class='fa-solid fa-video'></i> Квантование потока...";

        setTimeout(() => {
            peerConnection.setRemoteDescription(new RTCSessionDescription(pendingOffer)).then(() => {
                peerConnection.createAnswer().then(answer => {
                    peerConnection.setLocalDescription(answer).then(() => {
                        if (ws) ws.send(makeRtcPacket("answer", answer));
                    });
                });
            });
        }, 1000);
    }

    function declineCall() {
        document.getElementById("incomingCallModal").style.display = "none";
        if (ws) ws.send(JSON.stringify({ type: "bye", sender: myUsername, target: callSenderId }));
        pendingOffer = null;
    }

    function endCallSignal() {
        if (ws) ws.send(JSON.stringify({ type: "bye", sender: myUsername, target: activeChatTarget }));
        endCall();
    }

    function endCall() {
        if (peerConnection) {
            peerConnection.close();
            peerConnection = null;
        }
        const lv = document.getElementById("localVideo");
        const rv = document.getElementById("remoteVideo");
        if (lv.srcObject) lv.srcObject.getTracks().forEach(t => t.stop());
        if (rv.srcObject) rv.srcObject.getTracks().forEach(t => t.stop());
        lv.srcObject = null;
        rv.srcObject = null;
        document.getElementById("startCallBtn").style.display = "flex";
        document.getElementById("endCallBtn").style.display = "none";
        document.getElementById("callStatus").innerHTML = "<i class='fa-solid fa-satellite-dish'></i> Канал закрыт. Модуль готов.";
    }
</script>

</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
async def get_messenger_ui():
    return HTMLResponse(content=html_layout)


@app.websocket("/ws/{username}")
async def websocket_endpoint(websocket: WebSocket, username: str):
    await db.connect(websocket, username)

    join_packet = {
        "type": "global_msg",
        "contentType": "system",
        "text": f"🚀 Сущность @{username} вошла в пространство Nirogram"
    }
    await db.broadcast_global_chat(join_packet)

    try:
        while True:
            raw_data = await websocket.receive_text()
            try:
                packet = json.loads(raw_data)
                p_type = packet.get("type")

                if p_type == "req_private_history":
                    await db.send_history_request(username, packet.get("target"))
                    continue

                if p_type == "change_status":
                    await db.update_custom_status(username, packet.get("status"))
                    continue

                if p_type == "typing":
                    await db.send_personal_message(raw_data, packet.get("target"))
                    continue

                if p_type in ["offer", "answer", "candidate", "bye"]:
                    await db.send_personal_message(raw_data, packet.get("target"))
                    continue

                if p_type == "private_msg":
                    await db.send_private_payload(username, packet.get("target"), packet)
                else:
                    await db.broadcast_global_chat(packet)

            except Exception:
                pass

    except WebSocketDisconnect:
        # При разрыве соединения ПОЛНОСТЬЮ удаляем пользователя
        db.disconnect(username)
        await db.broadcast_system_data()

        leave_packet = {
            "type": "global_msg",
            "contentType": "system",
            "text": f"❌ Сущность @{username} покинула орбиту Nirogram"
        }
        await db.broadcast_global_chat(leave_packet)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    uvicorn.run(app, host="0.0.0.0", port=port)