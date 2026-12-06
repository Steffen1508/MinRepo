"""Tester A.3-serveren mod alle endpoints. Kør serveren først (fastapi dev main.py).

Bruger et lille genereret billede, så testen ikke afhænger af filer.
"""
import base64
import io
import json
import sys

import requests
from PIL import Image

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"


def show(label, r):
    body = r.text if len(r.text) < 400 else r.text[:400] + "..."
    print(f"{label:<38} {r.status_code}  {body}")


def main():
    show("GET /v1/hello?name=Steffen", requests.get(f"{BASE}/v1/hello", params={"name": "Steffen"}))
    r = requests.get(f"{BASE}/v1/hello/Steffen")
    show("GET /v1/hello/Steffen", r)
    print(f"{'':<38} headers: X-Served-By={r.headers.get('X-Served-By')}, X-Process-Time-ms={r.headers.get('X-Process-Time-ms')}")
    show("POST /v1/chat (gyldig)", requests.post(f"{BASE}/v1/chat", json={"message": "hej"}))
    show("POST /v1/chat {} -> 422", requests.post(f"{BASE}/v1/chat", json={}))
    show("POST /v1/chat message=123 -> 422", requests.post(f"{BASE}/v1/chat", json={"message": 123}))

    print("POST /v1/chat/stream:", end=" ", flush=True)
    with requests.post(f"{BASE}/v1/chat/stream", json={"message": "stream mig"}, stream=True) as r:
        for line in r.iter_lines(decode_unicode=True):
            if line.startswith("data:") and "[DONE]" not in line:
                print(json.loads(line[5:])["token"], end="", flush=True)
    print()

    buf = io.BytesIO()
    Image.new("RGB", (640, 480), (200, 30, 30)).save(buf, "PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()
    show("POST /v1/image/info (640x480 PNG)", requests.post(f"{BASE}/v1/image/info", json={"image": b64}))
    show("POST /v1/image/info (ugyldig) -> 400", requests.post(f"{BASE}/v1/image/info", json={"image": "ikke base64!!"}))


if __name__ == "__main__":
    main()
