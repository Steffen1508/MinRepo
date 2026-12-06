"""Pydantic-skemaer: validerer input (-> 422 ved fejl) og dokumenterer output i /docs."""
from typing import Literal

from pydantic import BaseModel, Field


class ImageIn(BaseModel):
    image: str = Field(..., description="Base64-kodet JPEG/PNG/WebP (data:-URL-præfiks er tilladt)")


class ClassifyIn(ImageIn):
    model: str | None = Field(None, description="Klassifikator fra /v1/models. Standard: den første.")
    top_k: int = Field(5, ge=1, le=20)


class Prediction(BaseModel):
    label: str
    confidence: float


class ClassifyOut(BaseModel):
    model: str
    device: str
    inference_ms: float
    image_size: tuple[int, int]
    predictions: list[Prediction]


class DetectIn(ImageIn):
    score_threshold: float = Field(0.5, ge=0.0, le=1.0)
    classes: list[str] | None = Field(None, description="Filtrér til disse COCO-klasser, fx ['bird','airplane']")
    annotate: bool = Field(False, description="Returnér billedet med tegnede bokse (Base64 JPEG)")


class Detection(BaseModel):
    label: str
    score: float
    box: list[float] = Field(..., description="[x1, y1, x2, y2] i pixels")


class DetectOut(BaseModel):
    model: str
    device: str
    inference_ms: float
    image_size: tuple[int, int]
    count: int
    counts_by_label: dict[str, int]
    detections: list[Detection]
    annotated_image: str | None = None


class DescribeOut(BaseModel):
    description: str
    generated_by: str
    detections: list[Detection]
    top_classes: list[Prediction]
    total_ms: float


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(..., max_length=8000)


class ChatCompletionIn(BaseModel):
    """OpenAI-kompatibel request-body, så eksisterende klienter (og A.2-chatbotten) virker uændret."""
    model: str | None = None
    messages: list[ChatMessage] = Field(..., min_length=1, max_length=50)
    max_tokens: int = Field(256, ge=1, le=1024)
    temperature: float = Field(0.7, ge=0.0, le=2.0)
    stream: bool = False


class ModelOut(BaseModel):
    id: str
    task: str
    source: str
    params_m: float | None
    labels: int | None


class UsageOut(BaseModel):
    user: str
    rate_limit: str
    remaining_in_window: int
    total_requests: int
    by_endpoint: dict[str, int]
    by_status: dict[str, int]
    avg_latency_ms: float | None


class CreateUserIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, pattern=r"^[\w.-]+$")
    rate_limit: int | None = Field(None, ge=1, le=10000)


class CreateUserOut(BaseModel):
    name: str
    api_key: str
    rate_limit: int
    note: str = "Gem nøglen nu – den kan ikke vises igen."
