# Miniprojekt – SkyWatch AI API

Containeriseret AI API-server med **lokale** modeller + klientprogram + rapport.

| Krav (fra kursussiden) | Opfyldt af |
|---|---|
| Mere end ét endpoint | 8 endpoints: `/health`, `/v1/models`, `/v1/image/{classify,detect,describe}`, `/v1/chat/completions`, `/v1/usage`, `/v1/admin/users` |
| Mindst ét AI-endpoint | 4 modeller: EfficientNet-B0 + ResNet-18 (klassifikation), Faster R-CNN (detektion), Qwen2.5-0.5B (chat) |
| Ikke bare proxy til OpenAI/Google | Alt kører i containeren |
| Deployet som container | `Dockerfile` (CPU, multi-stage), `Dockerfile.gpu`, `docker-compose.yml` |
| Klientprogram | `client/skywatch_client.py` (demo, bench, alle endpoints) |
| Rapport 3–8 sider | `report/rapport.md` (udkast med målte tal) |
| **Bonus:** DB-nøgler, usage, rate limit | SQLite, hashede nøgler, sliding window pr. bruger, `/v1/usage` |
| **Bonus:** specialiseret hardware | `Dockerfile.gpu` + `docker-compose.gpu.yml` (CUDA 12.8, RTX 50-klar) |
| **Bonus:** offentlig HTTPS | `docker compose --profile https` med Caddy (auto Let's Encrypt) eller Nginx+Certbot fra B.4 |

## Kør lokalt uden Docker (udvikling)

```powershell
cd mini_project\server
$env:ENABLE_LLM="1"; $env:ADMIN_TOKEN="local-admin"
..\..\.venv\Scripts\python -m uvicorn app.main:app --reload       # http://127.0.0.1:8000/docs
# ny terminal:
..\..\.venv\Scripts\python -m app.manage create-user steffen        # printer nøglen
cd ..\client
$env:AI_API_KEY="sw-..."
..\..\.venv\Scripts\python skywatch_client.py demo ..\..\assets\sky_birds.jpg
```

## Kør med Docker

```powershell
cd mini_project\server
copy .env.server.example .env.server          # ret ADMIN_TOKEN
docker compose up -d --build                  # første build: ~5-10 min (henter torch + vægte)
docker compose logs -f api                    # vent på "Modeller indlæst"
docker compose exec api python -m app.manage create-user steffen
```
GPU: `docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build`

## Deploy offentligt med HTTPS (cloud-VM)
1. VM (Ubuntu 24.04), åbn 22/80/443, installér Docker (`..\B4_cloud\setup_vm.sh` eller `curl -fsSL https://get.docker.com | sh`).
2. DuckDNS-domæne → VM'ens IP.
3. På VM'en: `git clone` / `scp` mappen `server`, opret `.env.server`, så
   `DOMAIN=dit-navn.duckdns.org docker compose --profile https up -d --build`
4. Fra din PC: `python skywatch_client.py --url https://dit-navn.duckdns.org --key sw-... demo ..\..\assets\sky_birds.jpg`

## Tests
```powershell
cd mini_project\server; ..\..\.venv\Scripts\python -m pytest -q        # 11 tests, dummy-modeller, ~1 s
```

## A.2-chatbotten virker også (OpenAI-kompatibelt endpoint)
```powershell
$env:AI_API_KEY="sw-..."
..\A2_cli_chatbot\chatbot.py "Hvad er en container?" --base-url http://127.0.0.1:8000/v1 --key-env AI_API_KEY --stream
```

## Aflevering
```powershell
.\make_submission.ps1        # -> skywatch_submission.zip (rapport-PDF + server + klient)
```
