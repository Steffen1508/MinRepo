"""Klient til SkyWatch AI API.

  python skywatch_client.py health
  python skywatch_client.py models
  python skywatch_client.py classify billede.jpg [--model resnet18] [--top-k 5]
  python skywatch_client.py detect billede.jpg [--threshold 0.5] [--classes bird airplane] [--save ud.jpg]
  python skywatch_client.py describe billede.jpg
  python skywatch_client.py chat "Hvad er en GPU?" [--stream]
  python skywatch_client.py chat --repl
  python skywatch_client.py usage
  python skywatch_client.py demo billede.jpg              # kører ALLE endpoints + fejltests, printer rapport
  python skywatch_client.py bench billede.jpg -n 40 -c 8  # belastningstest: latency p50/p95, throughput

Server og nøgle:  --url / AI_API_URL   og   --key / AI_API_KEY   (eller ../../.env)
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from PIL import Image

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
except ImportError:
    pass

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


class ApiError(Exception):
    def __init__(self, status: int, detail: str, headers: dict | None = None):
        super().__init__(f"HTTP {status}: {detail}")
        self.status, self.detail, self.headers = status, detail, headers or {}


class SkyWatch:
    """Tynd wrapper om requests.Session – genbruger TCP/TLS-forbindelsen mellem kald (keep-alive)."""

    def __init__(self, url: str, key: str | None, timeout: float = 120):
        self.url = url.rstrip("/")
        self.timeout = timeout
        self.s = requests.Session()
        self.s.headers["User-Agent"] = "skywatch-client/1.0"
        if key:
            self.s.headers["Authorization"] = f"Bearer {key}"

    def _req(self, method: str, path: str, **kw) -> requests.Response:
        try:
            r = self.s.request(method, f"{self.url}{path}", timeout=self.timeout, **kw)
        except requests.exceptions.Timeout as e:
            raise ApiError(0, f"Timeout efter {self.timeout}s") from e
        except requests.exceptions.ConnectionError as e:
            raise ApiError(0, f"Kan ikke forbinde til {self.url}") from e
        if not r.ok:
            try:
                detail = r.json().get("detail", r.text)
            except ValueError:
                detail = r.text[:200]
            raise ApiError(r.status_code, json.dumps(detail, ensure_ascii=False) if not isinstance(detail, str) else detail,
                           dict(r.headers))
        return r

    @staticmethod
    def encode(path: str | Path, max_side: int = 1280) -> str:
        img = Image.open(path)
        img.thumbnail((max_side, max_side))  # mindre upload; modellerne skalerer alligevel ned til ~224-800 px
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "JPEG", quality=90)
        return base64.b64encode(buf.getvalue()).decode()

    def health(self):
        return self._req("GET", "/health").json()

    def models(self):
        return self._req("GET", "/v1/models").json()

    def classify(self, image_b64: str, model: str | None = None, top_k: int = 5):
        return self._req("POST", "/v1/image/classify", json={"image": image_b64, "model": model, "top_k": top_k}).json()

    def detect(self, image_b64: str, threshold=0.5, classes=None, annotate=False):
        return self._req("POST", "/v1/image/detect", json={"image": image_b64, "score_threshold": threshold,
                                                            "classes": classes, "annotate": annotate}).json()

    def describe(self, image_b64: str):
        return self._req("POST", "/v1/image/describe", json={"image": image_b64}).json()

    def usage(self):
        return self._req("GET", "/v1/usage").json()

    def chat(self, messages: list[dict], max_tokens=256):
        d = self._req("POST", "/v1/chat/completions", json={"messages": messages, "max_tokens": max_tokens}).json()
        return d["choices"][0]["message"]["content"]

    def chat_stream(self, messages: list[dict], max_tokens=256):
        r = self._req("POST", "/v1/chat/completions", json={"messages": messages, "max_tokens": max_tokens,
                                                             "stream": True}, stream=True)
        for line in r.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                return
            yield json.loads(data)["choices"][0]["delta"].get("content", "")


# Kommandoer
def fmt_preds(preds):
    return ", ".join(f"{p['label']} ({p['confidence']:.1%})" for p in preds)


def cmd_classify(api, a):
    d = api.classify(api.encode(a.image), a.model, a.top_k)
    print(f"{d['model']} på {d['device']} – {d['inference_ms']} ms – billede {d['image_size']}")
    for p in d["predictions"]:
        print(f"  {p['confidence']:>7.2%}  {'█' * int(p['confidence'] * 40):<40} {p['label']}")


def cmd_detect(api, a):
    d = api.detect(api.encode(a.image), a.threshold, a.classes, annotate=bool(a.save))
    print(f"{d['model']} på {d['device']} – {d['inference_ms']} ms – {d['count']} objekter: {d['counts_by_label']}")
    for det in d["detections"]:
        print(f"  {det['score']:.2f}  {det['label']:<12} box={det['box']}")
    if a.save:
        Path(a.save).parent.mkdir(parents=True, exist_ok=True)
        Path(a.save).write_bytes(base64.b64decode(d["annotated_image"]))
        print(f"Annoteret billede gemt i {a.save}")


def cmd_chat(api, a):
    history = []
    questions = iter(lambda: input("\ndig> ").strip(), "") if a.repl else [a.question]
    for q in questions:
        history.append({"role": "user", "content": q})
        if a.stream or a.repl:
            t0, first, parts = time.perf_counter(), None, []
            for piece in api.chat_stream(history):
                if piece and first is None:
                    first = time.perf_counter()
                print(piece, end="", flush=True)
                parts.append(piece)
            print(f"\n  [første token efter {(first or time.perf_counter()) - t0:.2f}s, i alt {time.perf_counter() - t0:.2f}s]")
            reply = "".join(parts)
        else:
            reply = api.chat(history)
            print(reply)
        history.append({"role": "assistant", "content": reply})


def check(name, fn, expect_status=None):
    """Kør ét testtrin og returnér (navn, ok, detalje)."""
    t0 = time.perf_counter()
    try:
        out = fn()
        ok = expect_status is None
        detail = out if isinstance(out, str) else ""
    except ApiError as e:
        ok = e.status == expect_status
        detail = f"HTTP {e.status} {e.detail[:60]}"
    ms = (time.perf_counter() - t0) * 1000
    print(f"  {'✔' if ok else '✘'} {name:<44} {ms:>8.0f} ms  {detail}")
    return ok


def cmd_demo(api, a):
    img = api.encode(a.image)
    h = api.health()
    print(f"Server {api.url}  version {h['version']}  device={h['device']}  modeller={h['models_loaded']}")
    models = api.models()
    tasks = {m["task"] for m in models}
    print("Modeller: " + ", ".join(f"{m['id']} ({m['task']})" for m in models))
    print("\nFunktionelle tests:")
    results = [
        check("GET /health", lambda: api.health()["status"]),
        check("GET /v1/models", lambda: f"{len(api.models())} modeller"),
        check("POST /v1/image/classify", lambda: fmt_preds(api.classify(img, top_k=3)["predictions"])),
    ]
    clf = [m["id"] for m in models if m["task"] == "image-classification"]
    if len(clf) > 1:
        results.append(check(f"POST /v1/image/classify model={clf[1]}",
                             lambda: fmt_preds(api.classify(img, clf[1], 3)["predictions"])))
    if "object-detection" in tasks:
        results.append(check("POST /v1/image/detect", lambda: str(api.detect(img)["counts_by_label"])))
    results.append(check("POST /v1/image/describe", lambda: api.describe(img)["description"][:90]))
    if "chat" in tasks:
        results.append(check("POST /v1/chat/completions",
                             lambda: api.chat([{"role": "user", "content": "Say hello in five words."}], 30)[:70]))
        results.append(check("POST /v1/chat/completions stream=true",
                             lambda: "".join(api.chat_stream([{"role": "user", "content": "Count to five."}], 30))[:70]))
    results.append(check("GET /v1/usage", lambda: f"{api.usage()['total_requests']} requests logget"))

    print("\nFejlhåndtering (forventede fejl):")
    anon = SkyWatch(api.url, None)
    bad = SkyWatch(api.url, "sw-forkert-nøgle")
    results += [
        check("Ingen nøgle -> 401", lambda: anon.classify(img), 401),
        check("Forkert nøgle -> 401", lambda: bad.classify(img), 401),
        check("Ugyldig Base64 -> 400", lambda: api.classify("ikke-base64!!"), 400),
        check("Ukendt model -> 404", lambda: api.classify(img, "gpt-9"), 404),
        check("top_k=999 -> 422 (Pydantic)", lambda: api.classify(img, top_k=999), 422),
    ]
    print(f"\n{sum(results)}/{len(results)} tests bestået")
    return 0 if all(results) else 1


def cmd_bench(api, a):
    """Sender n requests med c samtidige tråde og måler latency-fordeling og throughput."""
    img = api.encode(a.image)
    def call():
        if a.endpoint == "classify":
            return api.classify(img, top_k=1)
        return api.detect(img)

    def one(_):
        t0 = time.perf_counter()
        try:
            call()
            status = 200
        except ApiError as e:
            status = e.status
        return status, (time.perf_counter() - t0) * 1000

    call()  # warm-up
    t0 = time.perf_counter()
    with ThreadPoolExecutor(a.concurrency) as ex:
        res = list(ex.map(one, range(a.n)))
    wall = time.perf_counter() - t0
    lat = sorted(ms for s, ms in res if s == 200)
    codes = {s: sum(1 for x, _ in res if x == s) for s in {x for x, _ in res}}
    print(f"{a.endpoint}: n={a.n}, samtidighed={a.concurrency}, statuskoder={codes}")
    if lat:
        def p(q):
            index = min(len(lat) - 1, int(q * len(lat)))
            return lat[index]
        print(f"  latency  p50={p(.5):.0f} ms  p95={p(.95):.0f} ms  max={lat[-1]:.0f} ms  "
              f"gns={statistics.mean(lat):.0f} ms")
        print(f"  throughput {len(lat) / wall:.1f} requests/s  (væg-tid {wall:.1f}s)")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="SkyWatch AI API-klient")
    p.add_argument("--url", default=os.getenv("AI_API_URL", "http://127.0.0.1:8000"))
    p.add_argument("--key", default=os.getenv("AI_API_KEY"))
    p.add_argument("--timeout", type=float, default=120)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("health")
    sub.add_parser("models")
    sub.add_parser("usage")
    c = sub.add_parser("classify")
    c.add_argument("image")
    c.add_argument("--model")
    c.add_argument("--top-k", type=int, default=5)
    d = sub.add_parser("detect")
    d.add_argument("image")
    d.add_argument("--threshold", type=float, default=0.5)
    d.add_argument("--classes", nargs="+")
    d.add_argument("--save", help="Gem annoteret billede her")
    ds = sub.add_parser("describe")
    ds.add_argument("image")
    ch = sub.add_parser("chat")
    ch.add_argument("question", nargs="?")
    ch.add_argument("--stream", action="store_true")
    ch.add_argument("--repl", action="store_true")
    dm = sub.add_parser("demo")
    dm.add_argument("image")
    b = sub.add_parser("bench")
    b.add_argument("image")
    b.add_argument("-n", type=int, default=30)
    b.add_argument("-c", "--concurrency", type=int, default=4)
    b.add_argument("--endpoint", choices=["classify", "detect"], default="classify")
    a = p.parse_args(argv)

    api = SkyWatch(a.url, a.key, a.timeout)
    try:
        if a.cmd in ("health", "models", "usage"):
            print(json.dumps(getattr(api, a.cmd)(), indent=2, ensure_ascii=False))
        elif a.cmd == "describe":
            d = api.describe(api.encode(a.image))
            print(f"[{d['generated_by']}, {d['total_ms']} ms] {d['description']}")
        elif a.cmd == "chat" and not (a.question or a.repl):
            p.error("Angiv et spørgsmål eller --repl")
        else:
            return {"classify": cmd_classify, "detect": cmd_detect, "chat": cmd_chat,
                    "demo": cmd_demo, "bench": cmd_bench}[a.cmd](api, a) or 0
    except ApiError as e:
        retry = e.headers.get("Retry-After")
        print(f"Fejl: {e}" + (f" (prøv igen om {retry}s)" if retry else ""), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
