# AI-systemer og infrastruktur (DAKI3) – opgaver og miniprojekt

Løsninger til hver lektion fra kursusbloggen (blog.yanlincs.com/ai-system/) + miniprojektet.

| Mappe | Lektion | Indhold | Testet lokalt? |
|---|---|---|---|
| [A1_api_fundamentals](A1_api_fundamentals/) | A.1 API-grundbegreber | `requests.http`, curl-eksempler, 6 eksperimenter mod Gemini, observationer | Kræver `GEMINI_API_KEY` |
| [A2_cli_chatbot](A2_cli_chatbot/) | A.2 Python-klient | CLI-chatbot: OpenAI/kursus-protokol, billeder, streaming, REPL, fejlhåndtering | ✔ mod A3-serveren |
| [A3_first_server](A3_first_server/) | A.3 FastAPI | Hello, chat, SSE-stream, billed-info, Pydantic-validering + testscript | ✔ |
| [A4_ai_server](A4_ai_server/) | A.4 AI-server | ResNet-18-klassifikation, API-nøgler i SQLite, rate limit, request-log, LLM-stream | ✔ |
| [B1_hardware](B1_hardware/) | B.1 Hardware | Benchmark CPU/GPU, 4 modeller × 3 batchstørrelser + analyse | ✔ CPU (GPU: Colab/cu128) |
| [B2_containers](B2_containers/) | B.2 Containere | Docker-kommandoer, image vs. container, slim vs. alpine | Kræver Docker |
| [B3_ai_container](B3_ai_container/) | B.3 AI-containere | Dockerfile (CPU) og Dockerfile.gpu til A4-serveren | Kræver Docker |
| [B4_cloud](B4_cloud/) | B.4 Cloud | VM-setup, UFW, Nginx + Certbot, cloud-init, DuckDNS | Kræver VM |
| [B5_edge](B5_edge/) | B.5 Edge | WireGuard-tunnel, multi-arch build, SQLite-backup/restore, latency-sammenligning | Kræver enhed/VM |
| [mini_project](mini_project/) | Miniprojekt | **SkyWatch AI API** – server, Docker, klient, rapport | ✔ (uden Docker) |
| [eksamensnoter.md](eksamensnoter.md) | Eksamen | Noter til de 6 emner + disposition til 5-min-præsentationen | – |

## Opsætning
```powershell
python -m venv .venv --system-site-packages
.\.venv\Scripts\pip install -r mini_project\server\requirements.txt -r mini_project\client\requirements.txt
copy .env.example .env        # indsæt GEMINI_API_KEY (A.1/A.2)
```
PyTorch installeres separat (CPU: `pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu`,
RTX 50-serien: `.../whl/cu128`).

## Hurtig demo af miniprojektet
```powershell
cd mini_project\server
..\..\.venv\Scripts\python -m pytest -q                       # 11 tests
$env:ENABLE_LLM="1"; ..\..\.venv\Scripts\python -m uvicorn app.main:app
```
Se [mini_project/README.md](mini_project/README.md) for nøgler, Docker og HTTPS-deployment.
