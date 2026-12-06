"""Automatiske tests af API'et med dummy-modeller (kører på få sekunder, ingen vægte).

  cd mini_project/server && python -m pytest -q
Sæt SKYWATCH_REAL_MODELS=1 for at køre samme tests mod de rigtige modeller.
"""
import base64
import io
import json
import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ.setdefault("MODEL_BACKEND", "torch" if os.getenv("SKYWATCH_REAL_MODELS") else "dummy")
os.environ["ENABLE_LLM"] = os.getenv("ENABLE_LLM", "1" if os.environ["MODEL_BACKEND"] == "dummy" else "0")
os.environ["DEFAULT_RATE_LIMIT"] = "5"
os.environ["ADMIN_TOKEN"] = "test-admin"

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.db import create_user  # noqa: E402
from app.main import app  # noqa: E402


def img_b64(size=(320, 240), color=(30, 120, 220)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG")
    return base64.b64encode(buf.getvalue()).decode()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def key(client):
    import uuid
    return create_user(f"u-{uuid.uuid4().hex[:6]}", rate_limit=5)


def auth(k):
    return {"Authorization": f"Bearer {k}"}


def test_health_and_models_are_public(client):
    assert client.get("/health").json()["status"] == "ok"
    models = client.get("/v1/models").json()
    assert {m["task"] for m in models} >= {"image-classification", "object-detection"}


@pytest.mark.parametrize("headers,expected", [({}, 401), ({"Authorization": "Bearer forkert"}, 401)])
def test_auth_required(client, headers, expected):
    r = client.post("/v1/image/classify", json={"image": img_b64()}, headers=headers)
    assert r.status_code == expected


def test_classify(client, key):
    r = client.post("/v1/image/classify", json={"image": img_b64(), "top_k": 3}, headers=auth(key))
    assert r.status_code == 200, r.text
    d = r.json()
    assert len(d["predictions"]) == 3 and d["image_size"] == [320, 240]
    assert r.headers["X-RateLimit-Limit"] == "5" and "X-Request-ID" in r.headers


def test_classify_unknown_model_and_bad_input(client, key):
    assert client.post("/v1/image/classify", json={"image": img_b64(), "model": "nope"}, headers=auth(key)).status_code == 404
    assert client.post("/v1/image/classify", json={"image": "!!!"}, headers=auth(key)).status_code == 400
    assert client.post("/v1/image/classify", json={"top_k": 3}, headers=auth(key)).status_code == 422
    assert client.post("/v1/image/classify", json={"image": img_b64(), "top_k": 99}, headers=auth(key)).status_code == 422


def test_detect_with_annotation_and_filter(client, key):
    r = client.post("/v1/image/detect", json={"image": img_b64(), "score_threshold": 0.1, "annotate": True},
                    headers=auth(key))
    assert r.status_code == 200
    d = r.json()
    assert d["count"] == len(d["detections"])
    Image.open(io.BytesIO(base64.b64decode(d["annotated_image"])))  # gyldigt billede tilbage
    r = client.post("/v1/image/detect", json={"image": img_b64(), "classes": ["giraffe"]}, headers=auth(key))
    assert r.json()["count"] == 0


def test_describe(client, key):
    r = client.post("/v1/image/describe", json={"image": img_b64()}, headers=auth(key))
    assert r.status_code == 200 and r.json()["description"]


@pytest.mark.skipif(os.getenv("ENABLE_LLM") != "1", reason="LLM ikke aktiveret")
def test_chat_completions_and_stream(client, key):
    body = {"messages": [{"role": "user", "content": "hej"}], "max_tokens": 20}
    r = client.post("/v1/chat/completions", json=body, headers=auth(key))
    assert r.status_code == 200 and r.json()["choices"][0]["message"]["content"]
    with client.stream("POST", "/v1/chat/completions", json={**body, "stream": True}, headers=auth(key)) as r:
        lines = [ln for ln in r.iter_lines() if ln.startswith("data:")]
    assert lines[-1] == "data: [DONE]"
    text = "".join(json.loads(ln[5:])["choices"][0]["delta"].get("content", "") for ln in lines[:-1])
    assert text


def test_rate_limit_and_usage(client, key):
    codes = [client.post("/v1/image/classify", json={"image": img_b64()}, headers=auth(key)).status_code
             for _ in range(7)]
    assert codes == [200] * 5 + [429] * 2
    r = client.post("/v1/image/classify", json={"image": img_b64()}, headers=auth(key))
    assert int(r.headers["Retry-After"]) >= 1
    u = client.get("/v1/usage", headers=auth(key))  # usage er ikke rate-limited
    assert u.status_code == 200
    d = u.json()
    assert d["by_status"]["200"] == 5 and d["by_status"]["429"] == 3 and d["remaining_in_window"] == 0


def test_admin_create_user(client):
    assert client.post("/v1/admin/users", json={"name": "x"}).status_code == 403
    r = client.post("/v1/admin/users", json={"name": "carol", "rate_limit": 100},
                    headers={"X-Admin-Token": "test-admin"})
    assert r.status_code == 201
    k = r.json()["api_key"]
    assert client.get("/v1/usage", headers=auth(k)).json()["user"] == "carol"
    assert client.post("/v1/admin/users", json={"name": "carol"},
                       headers={"X-Admin-Token": "test-admin"}).status_code == 409


def test_image_too_large_rejected(client, key):
    huge = "A" * (12 * 1024 * 1024)  # ~9 MB efter Base64-dekodning
    assert client.post("/v1/image/classify", json={"image": huge}, headers=auth(key)).status_code == 413
