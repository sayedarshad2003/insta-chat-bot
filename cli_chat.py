"""
Terminal CLI chat for testing the Instagram Memory Chatbot.
Usage:
  python cli_chat.py --mode aatif --backend offline
  python cli_chat.py --mode who --backend gemini
"""
import argparse
from bot_engine import PERSONA_MODES, generate_reply


def main():
    parser = argparse.ArgumentParser(description="Instagram Memory Chatbot CLI")
    parser.add_argument("--mode", choices=list(PERSONA_MODES.keys()), default="aatif")
    parser.add_argument("--backend", choices=["offline", "gemini", "openai", "ollama"], default="offline")
    parser.add_argument("--model", default="")
    args = parser.parse_args()

    print(f"Loaded mode: {PERSONA_MODES[args.mode]['title']} | backend: {args.backend}")
    print("Type 'exit' to quit.\n")
    history = []

    while True:
        try:
            user_msg = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not user_msg or user_msg.lower() in {"exit", "quit"}:
            break
        res = generate_reply(
            mode_id=args.mode,
            user_message=user_msg,
            history=history,
            backend=args.backend,
            model=args.model,
        )
        print(f"Bot: {res['reply']}\n")
        history.append({"role": "user", "text": user_msg})
        history.append({"role": "bot", "text": res["reply"]})


if __name__ == "__main__":
    main()
