"""Modul A.4 – "Bring Your AI API Server to Life".

A.3-serveren med en RIGTIG model bag:
  * ResNet-18 (torchvision, ImageNet) indlæses ÉN gang ved opstart via `lifespan`
  * Inference kører i en tråd (`asyncio.to_thread`) så event-loopet ikke blokerer
  * Udv. 1: API-nøgler i SQLite (HTTPBearer), alle requests logges, GET /v1/usage
  * Udv. 2: sliding-window rate limit (5 requests / 60 s) -> 429 + Retry-After
  * Udv. 3: /v1/chat/stream med en lokal LLM (sæt ENABLE_LLM=1)

Kør:  python create_user.py alice bob      (én gang – printer nøgler)
      fastapi dev main.py
"""
import asyncio
import base64
import binascii
import io
import json
import logging
import os
import threading
import time
from contextlib import asynccontextmanager
from datetime import timedelta

import torch
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from db import ApiRequest, User, engine, hash_key, init_db, utcnow

log = logging.getLogger("uvicorn.error")
RATE_LIMIT = int(os.getenv("RATE_LIMIT", "5"))          # requests ...
RATE_WINDOW = int(os.getenv("RATE_WINDOW_SECONDS", "60"))  # ... pr. vindue
ENABLE_LLM = os.getenv("ENABLE_LLM", "0") == "1"
LLM_NAME = os.getenv("LLM_MODEL", "Qwen/Qwen2.5-0.5B-Instruct")

ml: dict = {}  # modeller lever her, delt mellem alle requests


# ------------------------------------------------------------------ lifespan
@asynccontextmanager
async def lifespan(app: FastAPI):
    from torchvision.models import ResNet18_Weights, resnet18

    init_db()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    t0 = time.perf_counter()
    weights = ResNet18_Weights.DEFAULT
    ml["model"] = resnet18(weights=weights).eval().to(device)
    ml["preprocess"] = weights.transforms()
    ml["labels"] = weights.meta["categories"]
    ml["device"] = device
    log.info("ResNet-18 indlæst på %s på %.2fs (sker kun ved opstart)", device, time.perf_counter() - t0)

    if ENABLE_LLM:
        from transformers import AutoModelForCausalLM, AutoTokenizer
        ml["tok"] = AutoTokenizer.from_pretrained(LLM_NAME)
        ml["llm"] = AutoModelForCausalLM.from_pretrained(LLM_NAME, torch_dtype="auto").to(device).eval()
        log.info("LLM %s indlæst", LLM_NAME)
    yield
    ml.clear()  # ryd op ved nedlukning


app = FastAPI(title="AI API Server (A.4)", version="0.4.0", lifespan=lifespan)
v1 = APIRouter(prefix="/v1", tags=["v1"])
bearer = HTTPBearer(auto_error=False)


# ------------------------------------------------------------------ auth + rate limit
def get_user(request: Request, cred: HTTPAuthorizationCredentials | None = Depends(bearer)) -> User:
    """Kun autentificering (bruges af /v1/usage, som ikke skal tælle med i rate limit)."""
    if cred is None:
        raise HTTPException(401, "Mangler API-nøgle (Authorization: Bearer <nøgle>)",
                            headers={"WWW-Authenticate": "Bearer"})
    with Session(engine) as db:
        user = db.scalar(select(User).where(User.key_hash == hash_key(cred.credentials)))
        if user is None:
            raise HTTPException(401, "Ugyldig API-nøgle", headers={"WWW-Authenticate": "Bearer"})
        request.state.user_id = user.id  # så middleware'en kan logge requesten
        db.expunge(user)
        return user


def rate_limited_user(request: Request, user: User = Depends(get_user)) -> User:
    """Autentificering + sliding-window rate limit. Bruges af de dyre AI-endpoints."""
    with Session(engine) as db:
        # Sliding window: tæl brugerens accepterede requests de sidste RATE_WINDOW sekunder.
        # (Fixed window ville nulstille ved hvert minutskifte og tillade 2x burst over grænsen.)
        since = utcnow() - timedelta(seconds=RATE_WINDOW)
        recent = db.scalars(
            select(ApiRequest.created_at)
            .where(ApiRequest.user_id == user.id, ApiRequest.created_at >= since, ApiRequest.status_code != 429,
                   ApiRequest.endpoint != "/v1/usage")
            .order_by(ApiRequest.created_at)
        ).all()
        if len(recent) >= RATE_LIMIT:
            retry = max(1, int((recent[0] + timedelta(seconds=RATE_WINDOW) - utcnow()).total_seconds()) + 1)
            raise HTTPException(429, f"Rate limit: maks {RATE_LIMIT} requests pr. {RATE_WINDOW}s",
                                headers={"Retry-After": str(retry)})
        return user


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Logger ALLE autentificerede requests – også dem der fejler (finally)."""
    t0 = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        uid = getattr(request.state, "user_id", None)
        if uid is not None:
            with Session(engine) as db:
                db.add(ApiRequest(user_id=uid, endpoint=request.url.path, status_code=status,
                                  latency_ms=(time.perf_counter() - t0) * 1000))
                db.commit()


# ------------------------------------------------------------------ schemas
class ClassifyRequest(BaseModel):
    image: str = Field(..., description="Base64-kodet billede")
    top_k: int = Field(5, ge=1, le=20)


class Prediction(BaseModel):
    label: str
    confidence: float


class ClassifyResponse(BaseModel):
    model: str
    device: str
    inference_ms: float
    predictions: list[Prediction]


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    max_new_tokens: int = Field(200, ge=1, le=1024)


# ------------------------------------------------------------------ inference
def decode_image(b64: str) -> Image.Image:
    if b64.startswith("data:"):
        b64 = b64.split(",", 1)[1]
    try:
        return Image.open(io.BytesIO(base64.b64decode(b64, validate=True))).convert("RGB")
    except (binascii.Error, ValueError, UnidentifiedImageError) as e:
        raise HTTPException(400, "Ugyldigt billede (forventer Base64-kodet JPEG/PNG)") from e


def classify_sync(img: Image.Image, top_k: int) -> tuple[list[Prediction], float]:
    """CPU/GPU-tung, synkron kode. Kaldes via asyncio.to_thread."""
    t0 = time.perf_counter()
    batch = ml["preprocess"](img).unsqueeze(0).to(ml["device"])
    with torch.no_grad():
        probs = ml["model"](batch).softmax(dim=1)[0]
    conf, idx = probs.topk(top_k)
    preds = [Prediction(label=ml["labels"][i], confidence=round(c, 4))
             for c, i in zip(conf.tolist(), idx.tolist())]
    return preds, (time.perf_counter() - t0) * 1000


# ------------------------------------------------------------------ endpoints
@v1.get("/hello")
def hello():
    return {"message": "Hej! AI-serveren kører.", "models": ["resnet18"] + (["llm"] if ENABLE_LLM else [])}


@v1.post("/classify", response_model=ClassifyResponse)
async def classify(req: ClassifyRequest, user: User = Depends(rate_limited_user)):
    img = decode_image(req.image)
    preds, ms = await asyncio.to_thread(classify_sync, img, req.top_k)
    return ClassifyResponse(model="resnet18", device=ml["device"], inference_ms=round(ms, 1), predictions=preds)


@v1.get("/usage")
def usage(user: User = Depends(get_user)):
    with Session(engine) as db:
        total = db.scalar(select(func.count()).select_from(ApiRequest).where(ApiRequest.user_id == user.id))
        by_ep = db.execute(select(ApiRequest.endpoint, func.count()).where(ApiRequest.user_id == user.id)
                           .group_by(ApiRequest.endpoint)).all()
    return {"user": user.name, "total_requests": total, "by_endpoint": dict(by_ep),
            "rate_limit": f"{RATE_LIMIT}/{RATE_WINDOW}s"}


@v1.post("/chat/stream")
async def chat_stream(req: ChatRequest, user: User = Depends(rate_limited_user)):
    if "llm" not in ml:
        raise HTTPException(503, "LLM er ikke aktiveret (start serveren med ENABLE_LLM=1)")
    from transformers import TextIteratorStreamer

    tok, llm = ml["tok"], ml["llm"]
    prompt = tok.apply_chat_template([{"role": "user", "content": req.message}],
                                     tokenize=False, add_generation_prompt=True)
    inputs = tok(prompt, return_tensors="pt").to(ml["device"])
    streamer = TextIteratorStreamer(tok, skip_prompt=True, skip_special_tokens=True)
    # generate() blokerer -> egen tråd; streameren er en kø vi læser tokens fra
    threading.Thread(target=llm.generate, kwargs=dict(**inputs, streamer=streamer,
                     max_new_tokens=req.max_new_tokens, do_sample=True, temperature=0.7)).start()

    async def events():
        it = iter(streamer)
        while True:
            token = await asyncio.to_thread(next, it, None)
            if token is None:
                break
            yield f"data: {json.dumps({'token': token})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


app.include_router(v1)
