"""Modul A.2 – "A Command Line Chatbot".

En lille CLI der sender et spørgsmål til en AI-chat-API med `requests` og printer svaret.

Understøtter to protokoller:
  --protocol openai  (standard) OpenAI-kompatibel /chat/completions. Virker med Gemini, OpenAI,
                     Ollama, vLLM, ... og med miniprojekt-serveren.
  --protocol course  Kursets simple format: POST {base}/chat {"message": ...}  (vores A.3-server)

Eksempler:
  python chatbot.py "Hvad er en GPU?"
  echo "Hvad er en port?" | python chatbot.py
  python chatbot.py "Hvad er på billedet?" --image kat.jpg
  python chatbot.py "Fortæl en historie" --stream
  python chatbot.py "hej" --protocol course --base-url http://127.0.0.1:8000/v1
  python chatbot.py --repl                     # interaktiv samtale med historik

Udvidelser fra opgaven: fejlhåndtering for alle typiske fejl, --image (Pillow+Base64), --stream (SSE).
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DEFAULT_BASE = os.getenv("CHAT_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai")
DEFAULT_MODEL = os.getenv("CHAT_MODEL", "gemini-2.5-flash")


class ChatError(Exception):
    """En fejl vi kan vise pænt for brugeren."""


# ---------------------------------------------------------------- billeder
def encode_image(path: str, max_side: int = 1024) -> str:
    """Åbn et billede, skalér det ned og returnér en Base64 data-URL.

    JSON er tekst, så rå bytes kan ikke stå i en body -> Base64 koder bytes som ASCII-tegn
    (koster ~33% mere plads, derfor skalerer vi ned først).
    """
    from PIL import Image  # importeres kun når det skal bruges

    try:
        img = Image.open(path)
    except (FileNotFoundError, OSError) as e:
        raise ChatError(f"Kan ikke åbne billedet '{path}': {e}") from e
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


# ---------------------------------------------------------------- requests
def build_request(args, messages: list[dict]) -> tuple[str, dict, dict]:
    headers = {"Content-Type": "application/json"}
    if args.api_key:
        headers["Authorization"] = f"Bearer {args.api_key}"
    base = args.base_url.rstrip("/")

    if args.protocol == "course":
        last = messages[-1]["content"]
        text = last if isinstance(last, str) else next(p["text"] for p in last if p["type"] == "text")
        body: dict = {"message": text}
        if args.image:
            body["image"] = encode_image(args.image).split(",", 1)[1]
        url = f"{base}/chat/stream" if args.stream else f"{base}/chat"
        return url, headers, body

    body = {"model": args.model, "messages": messages}
    if args.stream:
        body["stream"] = True
    return f"{base}/chat/completions", headers, body


def post(url: str, headers: dict, body: dict, stream: bool, timeout: float) -> requests.Response:
    """Send requesten og oversæt alle typiske fejl til brugervenlige beskeder."""
    try:
        resp = requests.post(url, headers=headers, json=body, timeout=timeout, stream=stream)
    except requests.exceptions.Timeout as e:
        raise ChatError(f"Timeout efter {timeout}s – serveren svarede ikke i tide.") from e
    except requests.exceptions.ConnectionError as e:
        raise ChatError(f"Kunne ikke forbinde til {url} – er netværket/serveren oppe?") from e
    except requests.exceptions.RequestException as e:  # basisklassen for alt i requests
        raise ChatError(f"Netværksfejl: {e}") from e

    if resp.ok:
        return resp
    # Fejl-svar: forsøg at læse udbyderens forklaring
    try:
        detail = resp.json()
        if isinstance(detail, list):
            detail = detail[0]
        msg = (detail.get("error") or {}).get("message") if isinstance(detail.get("error"), dict) else None
        msg = msg or detail.get("detail") or detail.get("error") or detail
    except ValueError:
        msg = resp.text[:300]
    hints = {
        400: "Ugyldig request (forkert format eller ugyldig nøgle hos Gemini).",
        401: "Ugyldig eller manglende API-nøgle.",
        403: "Nøglen har ikke adgang til denne ressource.",
        404: "Forkert URL eller model-navn.",
        422: "Serveren afviste body'en (valideringsfejl).",
        429: "For mange requests / kvote brugt op – vent lidt og prøv igen.",
    }
    hint = hints.get(resp.status_code, "Serverfejl hos udbyderen." if resp.status_code >= 500 else "")
    raise ChatError(f"HTTP {resp.status_code}: {hint}\n  Detaljer: {msg}")


def parse_reply(args, resp: requests.Response) -> str:
    try:
        data = resp.json()
    except ValueError as e:
        raise ChatError("Svaret var ikke gyldig JSON.") from e
    try:
        if args.protocol == "course":
            return data["reply"]
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as e:
        raise ChatError(f"Uventet svarformat: {json.dumps(data)[:300]}") from e


def stream_reply(args, resp: requests.Response) -> str:
    """Læs Server-Sent Events linje for linje og print dem efterhånden som de kommer."""
    parts: list[str] = []
    for raw in resp.iter_lines(decode_unicode=True):
        if not raw or not raw.startswith("data:"):
            continue  # tomme linjer adskiller events; kommentarer/keep-alives ignoreres
        payload = raw[len("data:"):].strip()
        if payload == "[DONE]":
            break
        if args.protocol == "course":
            try:
                token = json.loads(payload).get("token", "")
            except ValueError:
                token = payload + " "
        else:
            try:
                delta = json.loads(payload)["choices"][0]["delta"]
            except (ValueError, KeyError, IndexError):
                continue
            token = delta.get("content") or ""
        print(token, end="", flush=True)
        parts.append(token)
    print()
    return "".join(parts)


def ask(args, messages: list[dict]) -> str:
    url, headers, body = build_request(args, messages)
    resp = post(url, headers, body, stream=args.stream, timeout=args.timeout)
    if args.stream:
        return stream_reply(args, resp)
    reply = parse_reply(args, resp)
    print(reply)
    return reply


def user_message(text: str, image: str | None) -> dict:
    if not image:
        return {"role": "user", "content": text}
    return {"role": "user", "content": [
        {"type": "text", "text": text},
        {"type": "image_url", "image_url": {"url": encode_image(image)}},
    ]}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="CLI-chatbot (Modul A.2)")
    p.add_argument("question", nargs="?", help="Spørgsmålet. Udelades -> læses fra stdin.")
    p.add_argument("--image", help="Vedhæft et lokalt billede")
    p.add_argument("--stream", action="store_true", help="Stream svaret ord for ord (SSE)")
    p.add_argument("--repl", action="store_true", help="Interaktiv samtale med historik")
    p.add_argument("--protocol", choices=["openai", "course"], default="openai")
    p.add_argument("--base-url", default=DEFAULT_BASE)
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--key-env", default="GEMINI_API_KEY", help="Miljøvariabel med API-nøglen")
    p.add_argument("--timeout", type=float, default=60.0)
    args = p.parse_args(argv)
    args.api_key = os.getenv(args.key_env)  # nøglen kommer ALDRIG fra kildekoden

    if not args.api_key and "127.0.0.1" not in args.base_url and "localhost" not in args.base_url:
        print(f"Advarsel: miljøvariablen {args.key_env} er ikke sat.", file=sys.stderr)

    try:
        if args.repl:
            history: list[dict] = []
            print("Skriv dit spørgsmål (tom linje / Ctrl+C for at stoppe)")
            while True:
                q = input("\ndig> ").strip()
                if not q:
                    return 0
                history.append(user_message(q, None))
                print("ai > ", end="", flush=True)
                history.append({"role": "assistant", "content": ask(args, history)})
        question = args.question or sys.stdin.readline().strip()
        if not question:
            p.error("Intet spørgsmål angivet")
        ask(args, [user_message(question, args.image)])
        return 0
    except ChatError as e:
        print(f"\nFejl: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nAfbrudt.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
