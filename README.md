# Insta Memory Bot

A retrieval-augmented chatbot built from Instagram DM JSON exports, powered by a local SQLite FTS5 memory index and selectable AI backends (Offline Memory, Gemini, OpenAI, or local Ollama).

## Features
- **Local Memory Indexing**: Parses Instagram DM JSON exports, cleans system/reaction noise, merges consecutive turns, and builds an FTS5 full-text search index.
- **Multiple Persona Modes**: Converse in the style of different chat participants or auto-reply in your own chat style.
- **Flexible AI Backends**:
  - **Offline Memory**: Works immediately with no API key by retrieving matching historical replies.
  - **Gemini API**: Uses `GEMINI_API_KEY`.
  - **OpenAI API**: Uses `OPENAI_API_KEY`.
  - **Local Ollama**: Connects to a local `ollama serve` instance.
- **Web & CLI Interfaces**: Includes both a local web chat UI (`http://127.0.0.1:8765`) and a terminal chat client.

## Workflow & Architecture
1. **Export & Index (`build_memory.py`)**: Reads Instagram `inbox` JSON exports, filters noise, extracts persona profiles, and writes `data/memory.sqlite` (FTS5) + `data/*_memory.md`.
2. **Retrieval & Generation (`bot_engine.py`)**: Queries `data/memory.sqlite` for relevant past conversational turns and constructs prompts for the selected backend.
3. **Interface (`web_app.py` / `cli_chat.py`)**: Serves the interactive chat UI or terminal loop and persists chat sessions locally.

> **Privacy Note**: The `data/` directory is excluded via `.gitignore` so personal Instagram DM exports and SQLite memory databases are never committed to version control.

## Project Structure
- `build_memory.py` — Parses Instagram JSON exports and builds `data/memory.sqlite`
- `bot_engine.py` — SQLite FTS5 retrieval and AI reply generation
- `web_app.py` — Local web chat UI (`http://127.0.0.1:8765`)
- `cli_chat.py` — Terminal chat interface

## Setup & Usage

1. **Clone the repository:**
   ```powershell
   git clone https://github.com/sayedarshad2003/insta-chat-bot.git
   cd insta-chat-bot
   ```

2. **Build your local memory database:**
   Update `INBOX_DIR` and `CHATS` in `build_memory.py` to point to your Instagram JSON export folder, then run:
   ```powershell
   python build_memory.py
   ```

3. **Start the Web Chat UI:**
   ```powershell
   python web_app.py
   ```
   Open `http://127.0.0.1:8765` in your browser, or run `python cli_chat.py` for the terminal interface.

4. **Configure an AI Backend (optional):**
   - Set `$env:GEMINI_API_KEY` for Gemini API
   - Set `$env:OPENAI_API_KEY` for OpenAI API
   - Or run `ollama serve` for Local Ollama
