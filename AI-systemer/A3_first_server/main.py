"""Modul A.3 – "Your First API Server" (FastAPI, hardcodede svar, ingen AI endnu).

Kør:   fastapi dev main.py          (auto-reload, http://127.0.0.1:8000, docs på /docs)

Endpoints (alle under /v1 via en APIRouter):
  GET  /v1/hello                  hardcodet hilsen  (+ query-param ?name=)
  GET  /v1/hello/{name}           samme, men med path-param
  POST /v1/chat                   {"message": str} -> ekko-svar        (Pydantic-validering -> 422)
  POST /v1/chat/stream            samme, men streamet ord for ord som SSE
  POST /v1/image/info             {"image": base64} -> bredde, højde, format
"""
import asyncio
import base64
import binascii
import io
import json
import time

from fastapi import APIRouter, FastAPI, Header, HTTPException, Response
from fastapi.responses import StreamingResponse
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field

app = FastAPI(title="Min første API-server", version="0.1.0")
v1 = APIRouter(prefix="/v1", tags=["v1"])


# ------------------------------------------------------------------ modeller
class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000, examples=["Hej server!"])
    image: str | None = Field(None, description="Valgfrit Base64-billede (ignoreres her)")


class ChatResponse(BaseModel):
    reply: str
    model: str = "echo-1"


class ImageRequest(BaseModel):
    image: str = Field(..., description="Base64-kodet billede (evt. med data:-præfiks)")


class ImageInfo(BaseModel):
    width: int
    height: int
    format: str | None
    mode: str
    bytes: int


# ------------------------------------------------------------------ endpoints
@v1.get("/hello")
def hello(name: str = "verden", user_agent: str | None = Header(default=None)):
    """Query-parameter: /v1/hello?name=Steffen. Header læses via dependency."""
    return {"message": f"Hej, {name}!", "your_user_agent": user_agent}


@v1.get("/hello/{name}")
def hello_path(name: str, response: Response):
    """Path-parameter: /v1/hello/Steffen. Viser også en custom response-header."""
    response.headers["X-Served-By"] = "A3-server"
    return {"message": f"Hej, {name}!"}


@v1.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    extra = " (og jeg modtog et billede)" if req.image else ""
    return ChatResponse(reply=f"Du skrev: '{req.message}'. Jeg er bare en ekko-server{extra}.")


async def _word_stream(text: str):
    """SSE-format: hver event er 'data: <payload>\\n\\n'. Afsluttes med [DONE] ligesom OpenAI."""
    for word in text.split():
        yield f"data: {json.dumps({'token': word + ' '})}\n\n"
        await asyncio.sleep(0.15)  # simulerer at en model genererer ét token ad gangen
    yield "data: [DONE]\n\n"


@v1.post("/chat/stream")
async def chat_stream(req: ChatRequest):
    reply = f"Du skrev: '{req.message}'. Dette svar bliver streamet ét ord ad gangen via Server-Sent Events."
    return StreamingResponse(_word_stream(reply), media_type="text/event-stream")


def decode_image(b64: str) -> tuple[Image.Image, int]:
    if b64.startswith("data:"):
        b64 = b64.split(",", 1)[1]
    try:
        raw = base64.b64decode(b64, validate=True)
        img = Image.open(io.BytesIO(raw))
        img.load()
    except (binascii.Error, ValueError) as e:
        raise HTTPException(400, "Feltet 'image' er ikke gyldig Base64") from e
    except UnidentifiedImageError as e:
        raise HTTPException(400, "Kunne ikke genkende billedformatet") from e
    return img, len(raw)


@v1.post("/image/info", response_model=ImageInfo)
def image_info(req: ImageRequest):
    img, n = decode_image(req.image)
    return ImageInfo(width=img.width, height=img.height, format=img.format, mode=img.mode, bytes=n)


app.include_router(v1)


@app.middleware("http")
async def timing_header(request, call_next):
    """Custom header på ALLE svar: hvor lang tid serveren brugte."""
    t0 = time.perf_counter()
    resp = await call_next(request)
    resp.headers["X-Process-Time-ms"] = f"{(time.perf_counter() - t0) * 1000:.1f}"
    return resp


@app.get("/")
def root():
    return {"docs": "/docs", "endpoints": ["/v1/hello", "/v1/chat", "/v1/chat/stream", "/v1/image/info"]}
