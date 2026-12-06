"""FastAPI-server til SkyWatch."""
import asyncio
import json
import logging
import time
import uuid
from collections import Counter
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse, StreamingResponse

from . import __version__
from .config import settings
from .db import SessionLocal, User, create_user, init_db
from .imaging import annotate, decode_image
from .models import registry
from .schemas import (ChatCompletionIn, ClassifyIn, ClassifyOut, CreateUserIn, CreateUserOut, DescribeOut,
                      DetectIn, DetectOut, ImageIn, ModelOut, UsageOut)
from .security import logging_middleware, rate_limit, require_admin, require_user, usage_for

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("skywatch")

# Begræns antallet af samtidige inferenser.
inference_slots: asyncio.Semaphore


@asynccontextmanager
async def lifespan(app: FastAPI):
    global inference_slots
    inference_slots = asyncio.Semaphore(settings.max_concurrent_inference)
    init_db()
    await asyncio.to_thread(registry.load)  # modellerne indlæses ÉN gang, ikke pr. request
    yield
    registry.unload()


app = FastAPI(
    title="SkyWatch AI API",
    version=__version__,
    description="Lokal AI API-server: billedklassifikation, objektdetektion, billedbeskrivelse og chat.",
    lifespan=lifespan,
)
app.middleware("http")(logging_middleware)
v1 = APIRouter(prefix="/v1")


async def run_inference(fn, *args):
    async with inference_slots:
        return await asyncio.to_thread(fn, *args)


# public
@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/docs")


@app.get("/health", tags=["status"])
def health():
    """Liveness/readiness til Docker HEALTHCHECK og overvågning – kræver ikke nøgle."""
    return {"status": "ok" if registry.info else "loading", "version": __version__,
            "device": registry.device, "models_loaded": len(registry.info), "load_seconds": registry.load_seconds}


@v1.get("/models", response_model=list[ModelOut], tags=["status"])
def list_models():
    return [ModelOut(**m.__dict__) for m in registry.info.values()]


# vision
@v1.post("/image/classify", response_model=ClassifyOut, tags=["vision"])
async def classify(body: ClassifyIn, request: Request, user: User = Depends(rate_limit)):
    name = body.model or settings.classifiers[0]
    if name not in settings.classifiers:
        raise HTTPException(404, f"Ukendt model '{name}'. Tilgængelige: {list(settings.classifiers)}")
    request.state.model = name
    img = decode_image(body.image)
    preds, ms = await run_inference(registry.classify, name, img, body.top_k)
    return ClassifyOut(model=name, device=registry.device, inference_ms=round(ms, 1),
                       image_size=img.size, predictions=preds)


@v1.post("/image/detect", response_model=DetectOut, tags=["vision"])
async def detect(body: DetectIn, request: Request, user: User = Depends(rate_limit)):
    if not registry.detector_id:
        raise HTTPException(503, "Detektoren er slået fra (ENABLE_DETECTOR=0)")
    request.state.model = registry.detector_id
    img = decode_image(body.image)
    dets, ms = await run_inference(registry.detect, img, body.score_threshold)
    if body.classes:
        wanted = {c.lower() for c in body.classes}
        dets = [d for d in dets if d["label"].lower() in wanted]
    annotated = None
    if body.annotate:
        annotated = await asyncio.to_thread(annotate, img, dets)
    return DetectOut(model=registry.detector_id, device=registry.device, inference_ms=round(ms, 1),
                     image_size=img.size, count=len(dets), counts_by_label=dict(Counter(d["label"] for d in dets)),
                     detections=dets, annotated_image=annotated)


def _template_description(counts: Counter, top: list[dict]) -> str:
    if counts:
        parts = [f"{n} × {label}" for label, n in counts.most_common()]
        objects = "Billedet indeholder " + ", ".join(parts) + "."
    else:
        objects = "Der blev ikke fundet nogen kendte objekter."
    return f"{objects} Scenen ligner mest '{top[0]['label']}' ({top[0]['confidence']:.0%})."


@v1.post("/image/describe", response_model=DescribeOut, tags=["vision"])
async def describe(body: ImageIn, request: Request, user: User = Depends(rate_limit)):
    """Pipeline af tre modeller: detektor + klassifikator -> LLM formulerer en beskrivelse."""
    t0 = time.perf_counter()
    img = decode_image(body.image)
    top, _ = await run_inference(registry.classify, settings.classifiers[0], img, 3)
    dets: list[dict] = []
    if registry.detector_id:
        dets, _ = await run_inference(registry.detect, img, 0.5)
    counts = Counter(d["label"] for d in dets)
    facts = _template_description(counts, top)
    if registry.llm_id:
        request.state.model = registry.llm_id
        objects = ", ".join(f"{n} {label}{'s' if n > 1 else ''}" for label, n in counts.most_common()) or "no objects"
        msgs = [{"role": "system", "content": "You write one short factual sentence describing an image for a "
                 "monitoring dashboard. Use ONLY the facts given. Never invent places, colours or objects."},
                {"role": "user", "content": f"Facts: object detector found {objects}. "
                 f"Scene classifier top guess: {top[0]['label']}. Write the sentence."}]
        text, _, _ = await run_inference(registry.chat, msgs, 60, 0.0)  # temperature 0 = deterministisk
        generated_by = registry.llm_id
    else:
        text, generated_by = facts, "template"
    return DescribeOut(description=text, generated_by=generated_by, detections=dets, top_classes=top,
                       total_ms=round((time.perf_counter() - t0) * 1000, 1))


# chat
@v1.post("/chat/completions", tags=["chat"])
async def chat_completions(body: ChatCompletionIn, request: Request, user: User = Depends(rate_limit)):
    """OpenAI-kompatibelt format: virker med A.2-chatbotten, openai-SDK'et, curl osv."""
    if not registry.llm_id:
        raise HTTPException(503, "LLM er ikke aktiveret på denne server (ENABLE_LLM=1)")
    request.state.model = registry.llm_id
    msgs = [m.model_dump() for m in body.messages]
    cid, created = f"chatcmpl-{uuid.uuid4().hex[:16]}", int(time.time())

    if not body.stream:
        text, p_tok, c_tok = await run_inference(registry.chat, msgs, body.max_tokens, body.temperature)
        return {"id": cid, "object": "chat.completion", "created": created, "model": registry.llm_id,
                "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": p_tok, "completion_tokens": c_tok, "total_tokens": p_tok + c_tok}}

    async def sse():
        def chunk(delta: dict, finish=None) -> str:
            return "data: " + json.dumps({"id": cid, "object": "chat.completion.chunk", "created": created,
                                          "model": registry.llm_id,
                                          "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}) + "\n\n"

        async with inference_slots:
            yield chunk({"role": "assistant"})
            it = registry.chat_stream(msgs, body.max_tokens, body.temperature)
            while (piece := await asyncio.to_thread(next, it, None)) is not None:
                if piece:
                    yield chunk({"content": piece})
                if await request.is_disconnected():  # klienten gik – stop med at sende
                    break
            yield chunk({}, "stop")
            yield "data: [DONE]\n\n"

    return StreamingResponse(sse(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# account / admin
@v1.get("/usage", response_model=UsageOut, tags=["account"])
def usage(user: User = Depends(require_user)):
    return usage_for(user)


@v1.post("/admin/users", response_model=CreateUserOut, status_code=201, tags=["admin"],
         dependencies=[Depends(require_admin)])
def admin_create_user(body: CreateUserIn):
    with SessionLocal() as db:
        if db.query(User).filter_by(name=body.name).first():
            raise HTTPException(409, f"Brugeren '{body.name}' findes allerede")
    key = create_user(body.name, body.rate_limit)
    return CreateUserOut(name=body.name, api_key=key, rate_limit=body.rate_limit or settings.default_rate_limit)


app.include_router(v1)
