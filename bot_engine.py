"""
Core RAG + Persona chatbot engine for Instagram chat memories.
Supports Gemini API, OpenAI API, local Ollama, and Offline Memory mode.
"""
import json
import os
import re
import sqlite3
import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "memory.sqlite")
SESSION_DB_PATH = os.path.join(DATA_DIR, "bot_sessions.sqlite")
PERSONAS_PATH = os.path.join(DATA_DIR, "personas.json")

SEARCH_STOPWORDS = {
    "the", "and", "for", "you", "are", "was", "were", "that", "this", "with",
    "have", "has", "had", "not", "but", "what", "when", "where", "who", "why",
    "how", "hai", "hain", "ho", "tha", "thi", "the", "kya", "kyu", "kyun",
    "kaise", "kaisa", "kab", "kaha", "kahan", "bhai", "bhaii", "bhaiii", "yaar",
    "aur", "par", "toh", "bhi", "nahi", "nhi", "haan", "haa", "main", "mai",
    "mei", "hum", "tum", "tu", "tere", "mera", "meri", "mere", "kar", "kr",
    "raha", "rahi", "rahe", "hua", "hui", "hue", "bol", "bata", "dekh", "acha",
    "accha", "ok", "okay", "hmm", "lol", "bro",
}

PERSONA_MODES = {
    "aatif": {
        "chat_key": "aatif",
        "role": "partner",
        "title": "Aatif (عاطف سید Aatif)",
        "description": "Talks like Aatif chatting with Arshad",
    },
    "who": {
        "chat_key": "who",
        "role": "partner",
        "title": "who? (Dikshita)",
        "description": "Talks like who? chatting with Arshad",
    },
    "arshad_to_aatif": {
        "chat_key": "aatif",
        "role": "arshad",
        "title": "Arshad (replying to Aatif)",
        "description": "Auto-replies as Arshad in your Aatif chat style",
    },
    "arshad_to_who": {
        "chat_key": "who",
        "role": "arshad",
        "title": "Arshad (replying to who?)",
        "description": "Auto-replies as Arshad in your who? chat style",
    },
}


def load_personas() -> dict:
    with open(PERSONAS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _init_session_db():
    conn = sqlite3.connect(SESSION_DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS session_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mode_id TEXT NOT NULL,
            role TEXT NOT NULL,
            text TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()


def load_session_history(mode_id: str, limit: int = 30) -> list[dict]:
    _init_session_db()
    conn = sqlite3.connect(SESSION_DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT role, text, created_at
        FROM (
            SELECT id, role, text, created_at
            FROM session_messages
            WHERE mode_id = ?
            ORDER BY id DESC
            LIMIT ?
        )
        ORDER BY id ASC
        """,
        (mode_id, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def append_session_turn(mode_id: str, user_text: str, bot_text: str):
    _init_session_db()
    conn = sqlite3.connect(SESSION_DB_PATH)
    conn.executemany(
        "INSERT INTO session_messages (mode_id, role, text) VALUES (?, ?, ?)",
        [(mode_id, "user", user_text), (mode_id, "bot", bot_text)],
    )
    conn.commit()
    conn.close()


def clear_session_history(mode_id: str):
    _init_session_db()
    conn = sqlite3.connect(SESSION_DB_PATH)
    conn.execute("DELETE FROM session_messages WHERE mode_id = ?", (mode_id,))
    conn.commit()
    conn.close()


def _fts_keywords(query: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9_]{2,}", query.lower())
    seen = set()
    content_tokens = []
    fallback_tokens = []
    for t in tokens:
        if t in seen:
            continue
        seen.add(t)
        if t in SEARCH_STOPWORDS:
            fallback_tokens.append(t)
        else:
            content_tokens.append(t)

    chosen = content_tokens[:10] if content_tokens else fallback_tokens[:6]
    if not chosen:
        return ""
    parts = []
    for t in chosen:
        if len(t) >= 3:
            parts.append(f'"{t}"*')
        else:
            parts.append(f'"{t}"')
    return " OR ".join(parts)


def retrieve_memories(
    chat_key: str,
    query: str,
    history: list[dict] | None = None,
    limit: int = 6,
) -> list[dict]:
    """Retrieve full past conversation windows from SQLite FTS5 across all history."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # Combine current message + last 2 user turns so follow-up questions keep topic context
    recent_user = " ".join(m["text"] for m in (history or [])[-4:] if m.get("role") == "user")
    combined_query = f"{query} {recent_user}".strip()

    fts_q = _fts_keywords(query) or _fts_keywords(combined_query)
    matched_indices = []
    if fts_q:
        try:
            cur.execute(
                """
                SELECT t.turn_idx, bm25(turns_fts) AS score
                FROM turns_fts
                JOIN turns t ON t.id = turns_fts.rowid
                WHERE turns_fts MATCH ? AND t.chat_key = ?
                ORDER BY score
                LIMIT ?
                """,
                (fts_q, chat_key, limit * 2),
            )
            matched_indices = [r["turn_idx"] for r in cur.fetchall()]
        except sqlite3.OperationalError:
            matched_indices = []

    # Fallback to most recent turns if no keyword match
    if not matched_indices:
        cur.execute(
            "SELECT turn_idx FROM turns WHERE chat_key = ? ORDER BY turn_idx DESC LIMIT ?",
            (chat_key, limit),
        )
        matched_indices = [r["turn_idx"] for r in cur.fetchall()]

    windows = []
    used_ranges = set()
    for idx in matched_indices:
        bucket = idx // 8
        if bucket in used_ranges:
            continue
        used_ranges.add(bucket)
        cur.execute(
            """
            SELECT turn_idx, sender, text, dt
            FROM turns
            WHERE chat_key = ? AND turn_idx BETWEEN ? AND ?
            ORDER BY turn_idx ASC
            """,
            (chat_key, max(0, idx - 3), idx + 4),
        )
        rows = [dict(r) for r in cur.fetchall()]
        if rows:
            windows.append({
                "dt": rows[0]["dt"],
                "turns": rows,
            })
        if len(windows) >= limit:
            break

    conn.close()
    return windows


def build_system_prompt(mode_id: str, personas: dict, memories: list[dict]) -> str:
    cfg = PERSONA_MODES[mode_id]
    chat_key = cfg["chat_key"]
    meta = personas[chat_key]

    if cfg["role"] == "partner":
        speaker_name = meta["partner_sender"]
        other_name = "arshad"
        stats = meta["partner_stats"]
    else:
        speaker_name = "arshad"
        other_name = meta["partner_sender"]
        stats = meta["arshad_stats"]

    examples_text = "\n".join(f"- {a}  -->  {b}" for a, b in meta.get("sample_exchanges", [])[:12])

    mem_blocks = []
    for i, w in enumerate(memories, 1):
        lines = [f"[Memory {i} | {w['dt']}]"]
        for t in w["turns"]:
            lines.append(f"{t['sender']}: {t['text']}")
        mem_blocks.append("\n".join(lines))
    memories_text = "\n\n".join(mem_blocks) if mem_blocks else "No specific past memory matched."

    return f"""You are roleplaying as "{speaker_name}" chatting on Instagram DM with "{other_name}".
Stay 100% in character. Never say you are an AI, bot, or language model.

STYLE & PERSONALITY:
- Average message length: ~{stats.get('avg_chars', 18)} characters (keep replies short, natural, and casual like real Instagram DMs; 1-3 short lines max).
- Language: Hinglish / casual Hindi-English mix matching the examples below.
- Frequent words/slang: {', '.join(stats.get('top_words', [])[:20])}
- Frequent emojis: {' '.join(stats.get('top_emojis', [])[:8])}

REAL EXAMPLE EXCHANGES (match this exact vibe and spelling style):
{examples_text}

RELEVANT PAST MEMORIES FROM YOUR CHAT HISTORY:
{memories_text}

Reply naturally as "{speaker_name}" to the latest message from "{other_name}"."""


def _offline_reply(mode_id: str, personas: dict, memories: list[dict]) -> str:
    cfg = PERSONA_MODES[mode_id]
    chat_key = cfg["chat_key"]
    target_sender = personas[chat_key]["partner_sender"] if cfg["role"] == "partner" else "arshad"

    for w in memories:
        for t in w["turns"]:
            if t["sender"] == target_sender and len(t["text"].strip()) > 1:
                return f"{t['text']}\n\n*(Offline memory match from {t['dt']} — add a Gemini/OpenAI key or Ollama for live AI generation)*"
    return "Haan bol?\n\n*(Offline mode — add a Gemini/OpenAI key or Ollama for live AI generation)*"


GEMINI_FALLBACK_MODELS = [
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.5-flash-lite",
]


def _call_gemini_once(system_prompt: str, convo_text: str, api_key: str, model: str) -> str:
    url = "https://generativelanguage.googleapis.com/v1beta/interactions"
    payload = {
        "model": model,
        "system_instruction": system_prompt,
        "input": convo_text,
    }
    resp = requests.post(
        url,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        json=payload,
        timeout=20,
    )
    resp.raise_for_status()
    data = resp.json()
    for step in reversed(data.get("steps", [])):
        if step.get("type") == "model_output":
            parts = step.get("content", [])
            text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
            if text:
                return text
    raise ValueError(f"Unexpected Gemini Interactions response: {data}")


def _call_gemini(system_prompt: str, history: list[dict], user_message: str, api_key: str, model: str) -> str:
    convo_lines = []
    for msg in history[-10:]:
        speaker = "User" if msg["role"] == "user" else "You"
        convo_lines.append(f"{speaker}: {msg['text']}")
    convo_lines.append(f"User: {user_message}")
    convo_lines.append("You:")
    convo_text = "\n".join(convo_lines)

    candidates = [model] if model else GEMINI_FALLBACK_MODELS
    last_err = None
    for candidate in candidates:
        try:
            return _call_gemini_once(system_prompt, convo_text, api_key, candidate)
        except requests.HTTPError as exc:
            last_err = exc
            status = exc.response.status_code if exc.response is not None else 0
            if status in (429, 500, 503, 504) and not model:
                continue
            raise
        except requests.RequestException as exc:
            last_err = exc
            if not model:
                continue
            raise
    raise RuntimeError(f"All Gemini models failed. Last error: {last_err}")


def _call_openai(system_prompt: str, history: list[dict], user_message: str, api_key: str, model: str) -> str:
    model = model or "gpt-4o-mini"
    messages = [{"role": "system", "content": system_prompt}]
    for msg in history[-10:]:
        role = "user" if msg["role"] == "user" else "assistant"
        messages.append({"role": role, "content": msg["text"]})
    messages.append({"role": "user", "content": user_message})

    resp = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={"model": model, "messages": messages, "temperature": 0.85, "max_tokens": 250},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"].strip()


def _call_ollama(system_prompt: str, history: list[dict], user_message: str, model: str, base_url: str) -> str:
    model = model or "llama3.2"
    base_url = (base_url or "http://localhost:11434").rstrip("/")
    messages = [{"role": "system", "content": system_prompt}]
    for msg in history[-10:]:
        role = "user" if msg["role"] == "user" else "assistant"
        messages.append({"role": role, "content": msg["text"]})
    messages.append({"role": "user", "content": user_message})

    resp = requests.post(
        f"{base_url}/api/chat",
        json={"model": model, "messages": messages, "stream": False},
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["message"]["content"].strip()


def generate_reply(
    mode_id: str,
    user_message: str,
    history: list[dict] | None = None,
    backend: str = "offline",
    api_key: str = "",
    model: str = "",
    ollama_url: str = "http://localhost:11434",
    persist: bool = True,
) -> dict:
    if mode_id not in PERSONA_MODES:
        raise ValueError(f"Unknown mode: {mode_id}")

    if history is None:
        history = load_session_history(mode_id, limit=20)
    personas = load_personas()
    chat_key = PERSONA_MODES[mode_id]["chat_key"]
    memories = retrieve_memories(chat_key, user_message, history=history, limit=6)
    system_prompt = build_system_prompt(mode_id, personas, memories)

    backend = (backend or "offline").lower()
    if backend == "gemini":
        key = api_key or os.environ.get("GEMINI_API_KEY", "")
        if not key:
            raise ValueError("Missing GEMINI_API_KEY.")
        reply = _call_gemini(system_prompt, history, user_message, key, model)
    elif backend == "openai":
        key = api_key or os.environ.get("OPENAI_API_KEY", "")
        if not key:
            raise ValueError("Missing OPENAI_API_KEY.")
        reply = _call_openai(system_prompt, history, user_message, key, model)
    elif backend == "ollama":
        reply = _call_ollama(system_prompt, history, user_message, model, ollama_url)
    else:
        reply = _offline_reply(mode_id, personas, memories)

    if persist:
        append_session_turn(mode_id, user_message, reply)

    return {
        "reply": reply,
        "memories": memories,
        "mode": mode_id,
    }
