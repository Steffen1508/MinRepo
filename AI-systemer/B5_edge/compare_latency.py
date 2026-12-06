"""B.5 udv. 2 – sammenlign responstid mellem flere deployments af samme server.

  python compare_latency.py --key sk-... --target lokal=http://127.0.0.1:8000/v1 --target edge=https://x.duckdns.org/v1

Måler to ting pr. target:
  * /hello    -> ren netværks-rundtur (næsten ingen serverarbejde)
  * /classify -> netværk + upload af billede + inferens
NB: /classify tæller mod rate limit – sæt RATE_LIMIT højt på serveren under målingen eller brug --n 4.
"""
import argparse
import base64
import io
import statistics
import time
from pathlib import Path

import requests
from PIL import Image

IMG = Path(__file__).resolve().parent.parent / "assets" / "sky_birds.jpg"


def b64_image() -> str:
    img = Image.open(IMG)
    img.thumbnail((512, 512))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG")
    return base64.b64encode(buf.getvalue()).decode()


def measure(fn, n: int) -> tuple[float, float]:
    fn()  # warm-up (DNS, TLS-handshake, keep-alive)
    ts = []
    for _ in range(n):
        t0 = time.perf_counter()
        fn().raise_for_status()
        ts.append((time.perf_counter() - t0) * 1000)
    return statistics.median(ts), max(ts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", action="append", required=True, help="navn=base_url")
    ap.add_argument("--key", required=True)
    ap.add_argument("--n", type=int, default=4)
    a = ap.parse_args()
    body = {"image": b64_image(), "top_k": 3}
    print(f"{'target':<10} {'hello median':>13} {'classify median':>16} {'classify max':>13}")
    for t in a.target:
        name, url = t.split("=", 1)
        s = requests.Session()
        s.headers["Authorization"] = f"Bearer {a.key}"
        h, _ = measure(lambda: s.get(f"{url}/hello", timeout=10), a.n)
        c, cmax = measure(lambda: s.post(f"{url}/classify", json=body, timeout=60), a.n)
        print(f"{name:<10} {h:>10.1f} ms {c:>13.1f} ms {cmax:>10.1f} ms")


if __name__ == "__main__":
    main()
