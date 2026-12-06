"""A.2-klienten udvidet til A.4: send et rigtigt billede og få forudsigelser tilbage.

  python classify_client.py ..\\assets\\boardgame.jpg --key sk-...
  python classify_client.py --usage --key sk-...
  python classify_client.py ..\\assets\\sky_birds.jpg --key sk-... --burst 8     # test rate limit
  python classify_client.py --no-key ..\\assets\\sky_birds.jpg                    # test 401
"""
import argparse
import base64
import io
import os
import sys

import requests
from PIL import Image


def encode(path: str) -> str:
    img = Image.open(path)
    img.thumbnail((1024, 1024))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode()


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("image", nargs="?")
    p.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    p.add_argument("--key", default=os.getenv("AI_API_KEY"))
    p.add_argument("--no-key", action="store_true")
    p.add_argument("--usage", action="store_true")
    p.add_argument("--burst", type=int, default=1, help="Send N requests i træk")
    a = p.parse_args()
    headers = {} if a.no_key or not a.key else {"Authorization": f"Bearer {a.key}"}

    try:
        if a.usage:
            r = requests.get(f"{a.base_url}/usage", headers=headers, timeout=10)
            print(r.status_code, r.json())
            return 0
        if not a.image:
            p.error("Angiv et billede")
        body = {"image": encode(a.image), "top_k": 5}
        for i in range(a.burst):
            r = requests.post(f"{a.base_url}/classify", headers=headers, json=body, timeout=60)
            if r.ok:
                d = r.json()
                top = ", ".join(f"{x['label']} ({x['confidence']:.1%})" for x in d["predictions"][:3])
                print(f"[{i + 1}] 200  {d['model']}@{d['device']} {d['inference_ms']} ms  ->  {top}")
            else:
                print(f"[{i + 1}] {r.status_code}  {r.json().get('detail')}  Retry-After={r.headers.get('Retry-After')}")
    except requests.exceptions.RequestException as e:
        print(f"Netværksfejl: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
