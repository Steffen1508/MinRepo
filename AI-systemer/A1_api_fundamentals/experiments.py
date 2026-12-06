"""Modul A.1 – kør alle opgavens eksperimenter mod Gemini-API'en og vis rå HTTP-svar.

Eksperimenter:
  1. Gyldig request              -> 200 OK, svar + metadata
  2. Andet prompt                -> samme struktur, andet indhold
  3. Ugyldig API-nøgle           -> 4xx med fejlbeskrivelse
  4. Manglende påkrævet felt     -> 400
  5. Ødelagt JSON                -> 400
  6. GET /models                 -> liste af modeller (GET har ingen body)

Kør:  python experiments.py   (kræver GEMINI_API_KEY i ../.env eller miljøet)
"""
import json
import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

HOST = "https://generativelanguage.googleapis.com"
MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
URL = f"{HOST}/v1beta/models/{MODEL}:generateContent"
KEY = os.getenv("GEMINI_API_KEY")


def body_for(prompt: str) -> dict:
    return {"contents": [{"parts": [{"text": prompt}]}]}


def show(title: str, resp: requests.Response, max_body: int = 900) -> None:
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")
    # Status-linjen: protokol, kode, årsag
    print(f"HTTP/1.1 {resp.status_code} {resp.reason}")
    for h in ("Content-Type", "Server", "Date"):
        if h in resp.headers:
            print(f"{h}: {resp.headers[h]}")
    try:
        data = resp.json()
    except ValueError:
        print(resp.text[:max_body])
        return
    text = json.dumps(data, indent=2, ensure_ascii=False)
    print(text[:max_body] + ("\n... (afkortet)" if len(text) > max_body else ""))

    if resp.ok and "candidates" in data:
        reply = data["candidates"][0]["content"]["parts"][0]["text"]
        usage = data.get("usageMetadata", {})
        print(f"\n-> Modellens svar: {reply.strip()[:200]}")
        print(f"-> Metadata: model={data.get('modelVersion')}, "
              f"prompt_tokens={usage.get('promptTokenCount')}, "
              f"svar_tokens={usage.get('candidatesTokenCount')}")
    elif not resp.ok:
        err = data.get("error", data) if isinstance(data, dict) else data
        print(f"\n-> Fejl: {err.get('status') if isinstance(err, dict) else ''} "
              f"{err.get('message') if isinstance(err, dict) else err}")


def main() -> int:
    if not KEY:
        print("Sæt GEMINI_API_KEY i ../.env (se ../.env.example)")
        return 1
    headers = {"x-goog-api-key": KEY, "Content-Type": "application/json"}
    s = requests.Session()

    show("1) Gyldig request", s.post(URL, headers=headers, json=body_for("Hvad er en API? Én sætning."), timeout=60))
    show("2) Andet prompt – samme struktur?", s.post(URL, headers=headers, json=body_for("Skriv et haiku om GPU'er."), timeout=60))
    show("3) Ugyldig nøgle", s.post(URL, headers={**headers, "x-goog-api-key": "invalid-key"}, json=body_for("hej"), timeout=60))
    show("4) Manglende påkrævet felt 'contents'", s.post(URL, headers=headers, json={"messages": "hej"}, timeout=60))
    show("5) Ødelagt JSON", s.post(URL, headers=headers, data='{"contents": [ {', timeout=60))
    show("6) GET liste over modeller", s.get(f"{HOST}/v1beta/models", headers={"x-goog-api-key": KEY}, timeout=60), max_body=500)
    return 0


if __name__ == "__main__":
    sys.exit(main())
