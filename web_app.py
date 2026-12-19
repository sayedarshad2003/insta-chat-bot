"""
Local Web Chat UI for testing the Instagram Memory Chatbot.
Run: python web_app.py
Then open http://127.0.0.1:8765 in your browser.
"""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse
from bot_engine import (
    PERSONA_MODES,
    clear_session_history,
    generate_reply,
    load_session_history,
)

HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Insta Memory Bot</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: #0d0f14; color: #e8ecf2; height: 100vh; display: flex; flex-direction: column;
  }
  header {
    padding: 12px 18px; background: #151923; border-bottom: 1px solid #252b3b;
    display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between;
  }
  .brand { font-weight: 700; font-size: 16px; color: #fff; }
  .controls { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  select, input {
    background: #1d2332; color: #e8ecf2; border: 1px solid #30384e;
    border-radius: 8px; padding: 6px 10px; font-size: 13px;
  }
  #chat {
    flex: 1; overflow-y: auto; padding: 18px; display: flex; flex-direction: column; gap: 12px;
    max-width: 860px; width: 100%; margin: 0 auto;
  }
  .msg { max-width: 78%; padding: 10px 14px; border-radius: 16px; line-height: 1.45; white-space: pre-wrap; font-size: 14px; }
  .user { align-self: flex-end; background: #3797f0; color: #fff; border-bottom-right-radius: 4px; }
  .bot { align-self: flex-start; background: #1e2433; color: #e8ecf2; border-bottom-left-radius: 4px; border: 1px solid #2b3347; }
  .mem-box { margin-top: 8px; font-size: 12px; color: #9aa5be; }
  .mem-box summary { cursor: pointer; color: #7aa7ff; }
  .mem-item { margin-top: 6px; padding: 6px 8px; background: #131722; border-radius: 6px; border: 1px solid #252c3f; }
  footer {
    padding: 12px 18px; background: #151923; border-top: 1px solid #252b3b;
  }
  .input-row {
    max-width: 860px; margin: 0 auto; display: flex; gap: 8px;
  }
  #msgInput { flex: 1; padding: 10px 14px; font-size: 14px; border-radius: 20px; }
  button {
    background: #3797f0; color: #fff; border: none; border-radius: 20px;
    padding: 10px 20px; font-weight: 600; cursor: pointer;
  }
  button:disabled { opacity: 0.5; cursor: not-allowed; }
</style>
</head>
<body>
<header>
  <div class="brand">Insta Memory Bot</div>
  <div class="controls">
    <select id="modeSelect"></select>
    <select id="backendSelect">
      <option value="offline">Offline Memory (No Key)</option>
      <option value="gemini">Gemini API</option>
      <option value="openai">OpenAI API</option>
      <option value="ollama">Local Ollama</option>
    </select>
    <input id="apiKeyInput" type="password" placeholder="API Key (if Gemini/OpenAI)" style="width: 190px;" />
    <input id="modelInput" type="text" placeholder="Model (auto: best Gemini)" style="width: 165px;" list="modelPresets" />
    <datalist id="modelPresets">
      <option value="gemini-3.8-flash"></option>
      <option value="gemini-3.7-flash"></option>
      <option value="gemini-3.5-flash-lite"></option>
      <option value="gemini-4-hydrogen"></option>
      <option value="gpt-4o-mini"></option>
      <option value="llama3.2"></option>
    </datalist>
    <button id="clearBtn" type="button" style="background:#2a3144;padding:6px 12px;border-radius:8px;font-size:13px;">Clear Chat</button>
  </div>
</header>

<div id="chat"></div>

<footer>
  <div class="input-row">
    <input id="msgInput" type="text" placeholder="Type a message..." autocomplete="off" />
    <button id="sendBtn">Send</button>
  </div>
</footer>

<script>
const MODES = __MODES_JSON__;
const modeSelect = document.getElementById("modeSelect");
const backendSelect = document.getElementById("backendSelect");
const apiKeyInput = document.getElementById("apiKeyInput");
const modelInput = document.getElementById("modelInput");
const chatEl = document.getElementById("chat");
const msgInput = document.getElementById("msgInput");
const sendBtn = document.getElementById("sendBtn");

let history = [];

for (const [id, info] of Object.entries(MODES)) {
  const opt = document.createElement("option");
  opt.value = id;
  opt.textContent = info.title;
  modeSelect.appendChild(opt);
}

async function loadHistory() {
  history = [];
  chatEl.innerHTML = "";
  const res = await fetch("/api/history?mode=" + encodeURIComponent(modeSelect.value));
  if (res.ok) {
    const data = await res.json();
    for (const m of (data.history || [])) {
      history.push({ role: m.role, text: m.text });
      addMessage(m.role, m.text);
    }
  }
}

modeSelect.addEventListener("change", loadHistory);
document.getElementById("clearBtn").addEventListener("click", async () => {
  await fetch("/api/clear", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode: modeSelect.value }),
  });
  history = [];
  chatEl.innerHTML = "";
});
loadHistory();

function addMessage(role, text, memories) {
  const div = document.createElement("div");
  div.className = "msg " + role;
  div.textContent = text;
  if (memories && memories.length) {
    const details = document.createElement("details");
    details.className = "mem-box";
    const summary = document.createElement("summary");
    summary.textContent = `Used ${memories.length} retrieved chat memories`;
    details.appendChild(summary);
    for (const m of memories) {
      const item = document.createElement("div");
      item.className = "mem-item";
      item.textContent = `[${m.dt}] ` + m.turns.map(t => `${t.sender}: ${t.text}`).join(" | ");
      details.appendChild(item);
    }
    div.appendChild(details);
  }
  chatEl.appendChild(div);
  chatEl.scrollTop = chatEl.scrollHeight;
}

async function sendMessage() {
  const text = msgInput.value.trim();
  if (!text) return;
  msgInput.value = "";
  addMessage("user", text);
  sendBtn.disabled = true;

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        mode: modeSelect.value,
        message: text,
        history,
        backend: backendSelect.value,
        api_key: apiKeyInput.value.trim(),
        model: modelInput.value.trim(),
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Request failed");
    history.push({ role: "user", text });
    history.push({ role: "bot", text: data.reply });
    addMessage("bot", data.reply, data.memories);
  } catch (err) {
    addMessage("bot", "Error: " + err.message);
  } finally {
    sendBtn.disabled = false;
    msgInput.focus();
  }
}

sendBtn.addEventListener("click", sendMessage);
msgInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") sendMessage();
});
</script>
</body>
</html>
""".replace("__MODES_JSON__", json.dumps(PERSONA_MODES))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/" or parsed.path == "/index.html":
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path == "/api/history":
            qs = parse_qs(parsed.query)
            mode = qs.get("mode", ["aatif"])[0]
            hist = load_session_history(mode, limit=30)
            body = json.dumps({"history": hist}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length)
        if self.path == "/api/chat":
            try:
                req = json.loads(raw.decode("utf-8"))
                result = generate_reply(
                    mode_id=req.get("mode", "aatif"),
                    user_message=req.get("message", ""),
                    history=req.get("history", None),
                    backend=req.get("backend", "offline"),
                    api_key=req.get("api_key", ""),
                    model=req.get("model", ""),
                )
                body = json.dumps(result, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
            except Exception as exc:
                body = json.dumps({"error": str(exc)}).encode("utf-8")
                self.send_response(400)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/clear":
            req = json.loads(raw.decode("utf-8") or "{}")
            clear_session_history(req.get("mode", "aatif"))
            body = b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)

    def log_message(self, format, *args):
        pass


def main():
    host, port = "127.0.0.1", 8765
    print(f"Insta Memory Bot running at http://{host}:{port}")
    HTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
