#!/usr/bin/env python3
"""Real-Time Chat Application - pure Python stdlib (no external dependencies).

Run:      python3 chat.py
Open:     http://localhost:8000  (open in 2+ browser tabs to see live chat)
Test:     python3 chat.py --selftest
"""

import json
import os
import queue
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PORT = 8000
HISTORY_FILE = "chat_history.json"
MAX_HISTORY = 200


def load_dotenv(path=".env"):
    """Minimal stdlib .env loader — real env vars take precedence."""
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                key, val = key.strip(), val.strip().strip("'\"")
                if key and key not in os.environ:
                    os.environ[key] = val
    except FileNotFoundError:
        pass


load_dotenv()

BOT_NAME = os.environ.get("BOT_NAME", "AI Bot")
OPENAI_KEY = os.environ.get("OPENAI_API_KEY", "")
if OPENAI_KEY.startswith("sk-your"):  # placeholder in .env — not a real key
    OPENAI_KEY = ""
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")

clients = {}  # queue -> username
lock = threading.Lock()
history = []
bot_busy = False


def load_history():
    global history
    try:
        with open(HISTORY_FILE) as f:
            history = json.load(f)[-MAX_HISTORY:]
    except (FileNotFoundError, json.JSONDecodeError):
        history = []


def save_history():
    with open(HISTORY_FILE, "w") as f:
        json.dump(history[-MAX_HISTORY:], f, ensure_ascii=False)


def broadcast(event):
    with lock:
        for q in list(clients):
            try:
                q.put_nowait(event)
            except queue.Full:
                pass


def roster_event():
    with lock:
        return {"type": "roster", "users": sorted(set(clients.values()))}


def bot_reply():
    global bot_busy
    with lock:
        if bot_busy or not OPENAI_KEY:
            return
        bot_busy = True
        transcript = [{"role": "system", "content":
                       "You are a friendly chat assistant in a real-time chat room. "
                       "Reply in 1-3 short casual sentences, like a participant in the "
                       "conversation. No markdown, no lists."}]
        for m in history[-12:]:
            role = "assistant" if m["user"] == BOT_NAME else "user"
            transcript.append({"role": role, "content": m["text"]})
    try:
        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=json.dumps({"model": OPENAI_MODEL, "messages": transcript,
                             "max_tokens": 300, "temperature": 0.7}).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + OPENAI_KEY})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read())
        text = data["choices"][0]["message"]["content"].strip()[:2000]
        if not text:
            return
        msg = {"type": "message", "user": BOT_NAME, "text": text, "ts": time.time()}
        with lock:
            history.append(msg)
            save_history()
        broadcast(msg)
    except Exception as e:
        print(f"[bot] reply failed: {e}", file=sys.stderr)
    finally:
        with lock:
            bot_busy = False


INDEX = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Real-Time Chat</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: system-ui, sans-serif; }
  [hidden] { display: none !important; }
  body { background: #0f172a; color: #e2e8f0; height: 100vh; display: flex; }
  #sidebar { width: 220px; background: #1e293b; padding: 16px; display: flex; flex-direction: column; }
  #sidebar h2 { font-size: 14px; text-transform: uppercase; color: #94a3b8; margin-bottom: 10px; }
  #users { list-style: none; flex: 1; }
  #users li { padding: 6px 8px; border-radius: 6px; margin-bottom: 4px; background: #334155; }
  #main { flex: 1; display: flex; flex-direction: column; }
  header { background: #1e293b; padding: 14px 20px; font-weight: 700; font-size: 18px; }
  header span { color: #22d3ee; }
  #status { float: right; font-size: 12px; font-weight: 400; color: #4ade80; }
  #messages { flex: 1; overflow-y: auto; padding: 16px 20px; }
  .msg { margin-bottom: 10px; max-width: 70%; }
  .meta { font-size: 11px; color: #94a3b8; margin-bottom: 2px; }
  .bubble { background: #334155; padding: 8px 12px; border-radius: 10px; display: inline-block; word-break: break-word; }
  .mine { margin-left: auto; text-align: right; }
  .mine .bubble { background: #0891b2; color: #fff; }
  #typing { height: 18px; font-size: 12px; color: #94a3b8; padding: 0 20px; }
  form { display: flex; gap: 8px; padding: 12px 20px; background: #1e293b; }
  form input { flex: 1; padding: 10px 12px; border-radius: 8px; border: 1px solid #334155; background: #0f172a; color: #e2e8f0; font-size: 14px; }
  #join input { width: 240px; padding: 10px 12px; border-radius: 8px; border: 1px solid #334155; background: #1e293b; color: #e2e8f0; font-size: 14px; }
  button { padding: 10px 18px; border: 0; border-radius: 8px; background: #0891b2; color: #fff; font-weight: 700; cursor: pointer; }
  #join { position: fixed; inset: 0; background: #0f172a; display: flex; align-items: center; justify-content: center; flex-direction: column; gap: 12px; }
  #join h1 { color: #22d3ee; font-size: 28px; }
</style>
</head>
<body>
<div id="join">
  <h1>&#128172; Real-Time Chat</h1>
  <input id="nameInput" placeholder="Enter your name" maxlength="20" autofocus>
  <button onclick="joinChat()">Join Chat</button>
</div>
<div id="sidebar" hidden>
  <h2>Online Users</h2>
  <ul id="users"></ul>
</div>
<div id="main" hidden>
  <header><span>&#128172;</span> Real-Time Chat <span id="status">connecting...</span></header>
  <div id="messages"></div>
  <div id="typing"></div>
  <form onsubmit="return sendMsg(event)">
    <input id="msgInput" placeholder="Type a message..." autocomplete="off">
    <button>Send</button>
  </form>
</div>
<script>
let me = '', es = null, lastTyping = 0;
const esc = t => { const d = document.createElement('div'); d.textContent = t; return d.innerHTML; };

function joinChat() {
  me = document.getElementById('nameInput').value.trim();
  if (!me) return;
  document.getElementById('join').style.display = 'none';
  document.getElementById('sidebar').hidden = false;
  document.getElementById('main').hidden = false;
  fetch('/history').then(r => r.json()).then(msgs => msgs.forEach(addMsg));
  es = new EventSource('/events?user=' + encodeURIComponent(me));
  es.onopen = () => document.getElementById('status').textContent = '● live';
  es.onmessage = e => handle(JSON.parse(e.data));
  es.onerror = () => document.getElementById('status').textContent = 'reconnecting...';
  document.getElementById('msgInput').focus();
}

function handle(ev) {
  if (ev.type === 'message') addMsg(ev);
  else if (ev.type === 'roster') {
    document.getElementById('users').innerHTML = ev.users.map(u => '<li>' + esc(u) + '</li>').join('');
  } else if (ev.type === 'typing') {
    if (ev.user !== me) {
      document.getElementById('typing').textContent = ev.user + ' is typing...';
      clearTimeout(window._t);
      window._t = setTimeout(() => document.getElementById('typing').textContent = '', 1500);
    }
  }
}

function addMsg(m) {
  const div = document.createElement('div');
  div.className = 'msg' + (m.user === me ? ' mine' : '');
  const time = new Date(m.ts).toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'});
  div.innerHTML = '<div class="meta">' + esc(m.user) + ' &middot; ' + time + '</div>' +
                  '<div class="bubble">' + esc(m.text) + '</div>';
  const box = document.getElementById('messages');
  box.appendChild(div);
  box.scrollTop = box.scrollHeight;
}

function sendMsg(e) {
  e.preventDefault();
  const input = document.getElementById('msgInput');
  const text = input.value.trim();
  if (!text) return false;
  fetch('/message', {method: 'POST', headers: {'Content-Type': 'application/json'},
                     body: JSON.stringify({user: me, text: text})});
  input.value = '';
  return false;
}

document.getElementById('msgInput').addEventListener('input', () => {
  const now = Date.now();
  if (now - lastTyping > 2000) {
    lastTyping = now;
    fetch('/typing', {method: 'POST', headers: {'Content-Type': 'application/json'},
                      body: JSON.stringify({user: me})});
  }
});

document.getElementById('nameInput').addEventListener('keydown', e => { if (e.key === 'Enter') joinChat(); });
</script>
</body>
</html>
"""


class Server(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], (ConnectionResetError, BrokenPipeError, TimeoutError)):
            return
        super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            body = INDEX.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path == "/history":
            self._json(history)
        elif parsed.path == "/events":
            self._stream(parse_qs(parsed.query).get("user", ["?"])[0])
        else:
            self.send_error(404)

    def _stream(self, user):
        q = queue.Queue(maxsize=100)
        with lock:
            clients[q] = user
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        broadcast(roster_event())
        try:
            self.wfile.write(b"data: " + json.dumps(roster_event()).encode() + b"\n\n")
            self.wfile.flush()
            while True:
                try:
                    event = q.get(timeout=15)
                except queue.Empty:
                    event = {"type": "ping"}
                self.wfile.write(b"data: " + json.dumps(event).encode() + b"\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with lock:
                clients.pop(q, None)
            broadcast(roster_event())

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self.send_error(400)
            return
        if self.path == "/message":
            text = str(data.get("text", "")).strip()[:2000]
            user = str(data.get("user", "?"))[:30]
            if not text:
                self.send_error(400)
                return
            msg = {"type": "message", "user": user, "text": text, "ts": time.time()}
            with lock:
                history.append(msg)
                save_history()
            broadcast(msg)
            if OPENAI_KEY and user != BOT_NAME:
                threading.Thread(target=bot_reply, daemon=True).start()
            self._json({"ok": True})
        elif self.path == "/typing":
            broadcast({"type": "typing", "user": str(data.get("user", ""))[:30]})
            self._json({"ok": True})
        else:
            self.send_error(404)


def selftest():
    global OPENAI_KEY
    OPENAI_KEY = ""  # never call the real API during tests
    load_history()
    server = Server(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    # two clients connect via SSE
    streams = []
    for u in ("alice", "bob"):
        resp = urllib.request.urlopen(f"{base}/events?user={u}", timeout=5)
        streams.append((u, resp))
    time.sleep(0.2)

    # alice sends a message, both streams must receive it
    req = urllib.request.Request(f"{base}/message", data=json.dumps(
        {"user": "alice", "text": "hello from test"}).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    urllib.request.urlopen(req, timeout=5).read()

    got = {}
    for u, resp in streams:
        while True:
            line = resp.readline().decode().strip()
            if not line.startswith("data: "):
                continue
            ev = json.loads(line[6:])
            if ev.get("type") == "message":
                got[u] = ev
                break
        resp.close()

    assert got["alice"]["text"] == "hello from test", got
    assert got["bob"]["text"] == "hello from test", got

    # persistence roundtrip
    hist = json.loads(urllib.request.urlopen(f"{base}/history", timeout=5).read())
    assert hist[-1]["text"] == "hello from test", hist

    # roster shows both users
    first = urllib.request.urlopen(f"{base}/events?user=carl", timeout=5).readline().decode().strip()
    roster = json.loads(first[6:])
    assert set(roster["users"]) >= {"alice", "bob", "carl"}, roster

    server.shutdown()
    print("selftest: OK (live SSE broadcast, history persistence, roster)")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        load_history()
        print(f"Real-Time Chat running on http://localhost:{PORT}")
        if OPENAI_KEY:
            print(f"AI bot enabled as '{BOT_NAME}' (model: {OPENAI_MODEL})")
        else:
            print("AI replies disabled — set OPENAI_API_KEY to enable")
        Server(("", PORT), Handler).serve_forever()
