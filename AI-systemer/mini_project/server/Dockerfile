# SkyWatch AI API – CPU-image (virker på enhver x86-64/ARM64-maskine med Docker)
#   docker build -t skywatch:1.0 .
#   docker run -d --name skywatch -p 8000:8000 -v skywatch-data:/data -e ENABLE_LLM=1 skywatch:1.0
#
# Multi-stage: "weights"-stadiet henter modelvægte én gang; slutimaget kopierer kun det færdige resultat.
ARG PYTHON=python:3.13-slim

# ---------------------------------------------------------------- 1) afhængigheder
FROM ${PYTHON} AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    TORCH_HOME=/models/torch HF_HOME=/models/hf
WORKDIR /app
# Tungeste og mest stabile lag først -> genbruges fra cache når koden ændres
RUN pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
RUN pip install -r requirements.txt

# ---------------------------------------------------------------- 2) bag modelvægte ind
FROM base AS weights
ARG LLM_MODEL=Qwen/Qwen2.5-0.5B-Instruct
ARG BAKE_LLM=1
RUN python -c "\
from torchvision.models import get_model, get_model_weights; \
from torchvision.models.detection import fasterrcnn_mobilenet_v3_large_fpn, FasterRCNN_MobileNet_V3_Large_FPN_Weights as W; \
[get_model(n, weights=get_model_weights(n).DEFAULT) for n in ('efficientnet_b0','resnet18')]; \
fasterrcnn_mobilenet_v3_large_fpn(weights=W.DEFAULT)"
RUN if [ "$BAKE_LLM" = "1" ]; then python -c "\
from huggingface_hub import snapshot_download; \
snapshot_download('${LLM_MODEL}', allow_patterns=['*.json','*.safetensors','*.txt','*.model'])"; fi

# ---------------------------------------------------------------- 3) runtime
FROM base AS runtime
COPY --from=weights /models /models
COPY app ./app
RUN useradd --uid 1000 --create-home skywatch && mkdir -p /data && chown skywatch /data
USER skywatch
ENV DATABASE_URL=sqlite:////data/skywatch.db HF_HUB_OFFLINE=1
EXPOSE 8000
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health').status==200 else 1)"
# Én worker: modellerne ligger i RAM pr. proces. Samtidighed håndteres af asyncio + tråde + semaphore.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
