# Modul B.3 – containeriser A.4-serveren (CPU).
# Byg fra AI-systemer-mappen:
#   docker build -t ai-server:a4 -f B3_ai_container/Dockerfile A4_ai_server
# (Dockerfile.dockerignore ved siden af denne fil bruges automatisk af BuildKit.)

# 1) Slim base: Debian + Python, uden compilere og docs (~120 MB i stedet for ~1 GB)
FROM python:3.13-slim

# 2) Fornuftige defaults: ingen .pyc-filer, log flushes straks, modelvægte i fast mappe
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TORCH_HOME=/models \
    DATABASE_URL=sqlite:////data/ai_api.db

WORKDIR /app

# 3) Tunge, sjældent ændrede lag FØRST -> genbruges fra cache når kun koden ændres.
#    CPU-wheel af torch er ~200 MB i stedet for ~2.5 GB med CUDA.
RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 4) Udv. 1: bag modelvægtene ind ved build-tid -> ingen download ved opstart, virker offline
RUN python -c "from torchvision.models import resnet18, ResNet18_Weights; resnet18(weights=ResNet18_Weights.DEFAULT)"

# 5) Koden til sidst – ændres oftest
COPY . .

# 6) Kør ikke som root i containeren
RUN useradd --create-home appuser && mkdir -p /data && chown appuser /data
USER appuser

# 7) Dokumentation af porten (publiceres med -p ved docker run)
EXPOSE 8000
VOLUME ["/data"]

# 8) 0.0.0.0 er påkrævet: 127.0.0.1 inde i containeren kan ikke nås via port-mapping
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
