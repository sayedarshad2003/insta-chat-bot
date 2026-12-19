"""
Parse Instagram JSON exports for selected chats, clean noise, merge consecutive turns,
extract persona profiles, and build a SQLite FTS5 memory index.
"""
import json
import os
import re
import sqlite3
from collections import Counter
from datetime import datetime

INBOX_DIR = r"E:\Arshad\ArshadInstaJSONData\your_instagram_activity\messages\inbox"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

CHATS = {
    "aatif": {
        "folder": "atfsydaatif_395865205135778",
        "partner_label": "Aatif",
    },
    "who": {
        "folder": "who_1963046004671326",
        "partner_label": "who?",
    },
}

NOISE_PREFIXES = (
    "Liked a message",
    "Reacted ",
    "You sent an attachment.",
    "You missed a ",
    "Audio call ",
    "Video chat ",
    "Started an audio call",
    "Started a video chat",
)

STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "were", "am", "i", "you", "me", "my",
    "to", "of", "in", "on", "at", "for", "and", "or", "but", "it", "this", "that",
    "hai", "h", "ho", "hi", "ka", "ki", "ke", "ko", "se", "me", "mein", "bhi",
    "toh", "to", "na", "nhi", "nahi", "kya", "aur", "par", "ye", "yeh", "wo",
    "woh", "tu", "tum", "main", "hum", "kar", "raha", "rahi", "tha", "thi",
}


def fix_encoding(text: str) -> str:
    """Fix Meta's latin1-escaped UTF-8 strings."""
    if not isinstance(text, str):
        return ""
    try:
        return text.encode("latin1").decode("utf-8")
    except Exception:
        return text


def is_noise(text: str) -> bool:
    if not text or not text.strip():
        return True
    t = text.strip()
    if any(t.startswith(p) for p in NOISE_PREFIXES):
        return True
    if t.endswith("sent an attachment."):
        return True
    if t.endswith("missed a video chat") or t.endswith("missed an audio call"):
        return True
    return False


def load_raw_messages(folder_name: str) -> list[dict]:
    chat_dir = os.path.join(INBOX_DIR, folder_name)
    files = sorted(
        [f for f in os.listdir(chat_dir) if f.startswith("message_") and f.endswith(".json")],
        key=lambda x: int(re.search(r"(\d+)", x).group(1)),
    )
    all_msgs = []
    for fname in files:
        with open(os.path.join(chat_dir, fname), "r", encoding="utf-8") as f:
            data = json.load(f)
            all_msgs.extend(data.get("messages", []))

    all_msgs.sort(key=lambda m: m.get("timestamp_ms", 0))
    cleaned = []
    for m in all_msgs:
        sender = fix_encoding(m.get("sender_name", "")).strip()
        if sender == "Meta AI":
            continue
        content = fix_encoding(m.get("content", "")).strip()
        if is_noise(content):
            continue
        cleaned.append({
            "sender": sender,
            "content": content,
            "ts": m.get("timestamp_ms", 0),
        })
    return cleaned


def merge_consecutive_turns(messages: list[dict], gap_ms: int = 180_000) -> list[dict]:
    """Merge consecutive messages from the same sender within 3 minutes into one turn."""
    if not messages:
        return []
    turns = []
    cur = {
        "sender": messages[0]["sender"],
        "text": messages[0]["content"],
        "ts": messages[0]["ts"],
        "count": 1,
    }
    for m in messages[1:]:
        if m["sender"] == cur["sender"] and (m["ts"] - cur["ts"]) <= gap_ms and cur["count"] < 8:
            cur["text"] += "\n" + m["content"]
            cur["ts"] = m["ts"]
            cur["count"] += 1
        else:
            turns.append(cur)
            cur = {
                "sender": m["sender"],
                "text": m["content"],
                "ts": m["ts"],
                "count": 1,
            }
    turns.append(cur)
    return turns


def extract_style_stats(messages: list[dict], speaker_name: str) -> dict:
    msgs = [m["content"] for m in messages if m["sender"] == speaker_name]
    if not msgs:
        return {}
    word_counts = Counter()
    emoji_counts = Counter()
    lengths = []
    for text in msgs:
        lengths.append(len(text))
        for w in re.findall(r"[A-Za-z0-9']+", text.lower()):
            if len(w) >= 2 and w not in STOPWORDS:
                word_counts[w] += 1
        for ch in text:
            if ord(ch) > 0x2600:
                emoji_counts[ch] += 1
    avg_len = sum(lengths) / len(lengths)
    return {
        "message_count": len(msgs),
        "avg_chars": round(avg_len, 1),
        "top_words": [w for w, _ in word_counts.most_common(25)],
        "top_emojis": [e for e, _ in emoji_counts.most_common(10)],
    }


def sample_exchanges(turns: list[dict], partner_sender: str, limit: int = 18) -> list[tuple[str, str]]:
    """Pick varied, natural 2-turn exchanges (arshad <-> partner) for few-shot style examples."""
    pairs = []
    step = max(1, len(turns) // 400)
    for i in range(0, len(turns) - 1, step):
        a, b = turns[i], turns[i + 1]
        if a["sender"] != b["sender"]:
            la, lb = len(a["text"]), len(b["text"])
            if 8 <= la <= 180 and 8 <= lb <= 180:
                pairs.append((f"{a['sender']}: {a['text']}", f"{b['sender']}: {b['text']}"))
                if len(pairs) >= limit:
                    break
    return pairs


def build_memory_markdown(
    key: str,
    partner_label: str,
    partner_sender: str,
    messages: list[dict],
    turns: list[dict],
) -> str:
    t0 = datetime.fromtimestamp(messages[0]["ts"] / 1000).strftime("%Y-%m-%d")
    t1 = datetime.fromtimestamp(messages[-1]["ts"] / 1000).strftime("%Y-%m-%d")
    partner_stats = extract_style_stats(messages, partner_sender)
    arshad_stats = extract_style_stats(messages, "arshad")
    examples = sample_exchanges(turns, partner_sender, limit=15)

    lines = [
        f"# Chat Memory & Persona: {partner_label} (`{key}`)",
        "",
        f"- **Date Range:** {t0} to {t1}",
        f"- **Clean Text Messages:** {len(messages):,}",
        f"- **Merged Conversation Turns:** {len(turns):,}",
        "",
        f"## {partner_label} Style Profile (`{partner_sender}`)",
        f"- Messages sent: {partner_stats.get('message_count', 0):,}",
        f"- Average message length: {partner_stats.get('avg_chars', 0)} chars",
        f"- Frequent words/slang: {', '.join(partner_stats.get('top_words', []))}",
        f"- Frequent emojis: {' '.join(partner_stats.get('top_emojis', []))}",
        "",
        "## Arshad Style Profile (`arshad`)",
        f"- Messages sent: {arshad_stats.get('message_count', 0):,}",
        f"- Average message length: {arshad_stats.get('avg_chars', 0)} chars",
        f"- Frequent words/slang: {', '.join(arshad_stats.get('top_words', []))}",
        f"- Frequent emojis: {' '.join(arshad_stats.get('top_emojis', []))}",
        "",
        "## Sample Real Exchanges",
    ]
    for a, b in examples:
        lines.append(f"- {a}  -->  {b}")
    lines.append("")
    return "\n".join(lines)


def build_sqlite_index(all_chat_turns: dict[str, list[dict]], db_path: str):
    if os.path.exists(db_path):
        os.remove(db_path)
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE turns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_key TEXT NOT NULL,
            turn_idx INTEGER NOT NULL,
            sender TEXT NOT NULL,
            text TEXT NOT NULL,
            ts INTEGER NOT NULL,
            dt TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE VIRTUAL TABLE turns_fts USING fts5(
            text,
            chat_key UNINDEXED,
            turn_idx UNINDEXED,
            content='turns',
            content_rowid='id'
        )
    """)

    rows = []
    for chat_key, turns in all_chat_turns.items():
        for idx, t in enumerate(turns):
            dt = datetime.fromtimestamp(t["ts"] / 1000).strftime("%Y-%m-%d %H:%M")
            rows.append((chat_key, idx, t["sender"], t["text"], t["ts"], dt))

    cur.executemany(
        "INSERT INTO turns (chat_key, turn_idx, sender, text, ts, dt) VALUES (?, ?, ?, ?, ?, ?)",
        rows,
    )
    cur.execute("INSERT INTO turns_fts(rowid, text, chat_key, turn_idx) SELECT id, text, chat_key, turn_idx FROM turns")
    cur.execute("CREATE INDEX idx_turns_chat_idx ON turns(chat_key, turn_idx)")
    conn.commit()
    conn.close()


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    all_chat_turns = {}
    metadata = {}

    for key, cfg in CHATS.items():
        print(f"Processing {key} ({cfg['folder']})...")
        messages = load_raw_messages(cfg["folder"])
        turns = merge_consecutive_turns(messages)
        all_chat_turns[key] = turns

        # Identify the partner's exact sender name
        senders = Counter(m["sender"] for m in messages)
        partner_sender = next((s for s, _ in senders.most_common() if s != "arshad"), cfg["partner_label"])

        turns_path = os.path.join(OUT_DIR, f"{key}_turns.json")
        with open(turns_path, "w", encoding="utf-8") as f:
            json.dump(turns, f, ensure_ascii=False, indent=2)

        mem_md = build_memory_markdown(key, cfg["partner_label"], partner_sender, messages, turns)
        mem_path = os.path.join(OUT_DIR, f"{key}_memory.md")
        with open(mem_path, "w", encoding="utf-8") as f:
            f.write(mem_md)

        metadata[key] = {
            "partner_label": cfg["partner_label"],
            "partner_sender": partner_sender,
            "clean_messages": len(messages),
            "merged_turns": len(turns),
            "partner_stats": extract_style_stats(messages, partner_sender),
            "arshad_stats": extract_style_stats(messages, "arshad"),
            "sample_exchanges": sample_exchanges(turns, partner_sender, limit=15),
        }
        print(f"  -> {len(messages):,} clean msgs, {len(turns):,} merged turns. Saved {mem_path}")

    with open(os.path.join(OUT_DIR, "personas.json"), "w", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)

    db_path = os.path.join(OUT_DIR, "memory.sqlite")
    print(f"Building SQLite FTS5 index at {db_path}...")
    build_sqlite_index(all_chat_turns, db_path)
    print("Done!")


if __name__ == "__main__":
    main()
