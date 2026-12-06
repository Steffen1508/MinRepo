---
title: "SkyWatch AI API – en containeriseret, lokal AI API-server"
subtitle: "Miniprojekt, AI-systemer og infrastruktur (DAKI3), AAU, efterår 2026"
author: "Steffen Joseph O'Donovan  ·  <tilføj gruppemedlemmer>"
date: "December 2026"
---

> **Udkast.** Tal i afsnit 4 er målt lokalt (CPU, AMD Ryzen, 6 tråde) den 6. december 2026.
> Afsnit markeret med ⟨…⟩ skal udfyldes når containeren er deployet (cloud/edge).
> Konvertér til PDF: `pandoc rapport.md -o rapport.pdf` eller åbn i VS Code → "Markdown PDF".

# 1. Introduktion

En AI-model er i sig selv bare vægte og en Python-funktion; først når den pakkes ind i software og
infrastruktur kan andre programmer bruge den. Dette projekt bygger **SkyWatch AI API**: en API-server
der kører flere AI-modeller *lokalt* og eksponerer dem via HTTP, pakket i en container og deployet
på en maskine, som en klient på en anden computer kan tale med.

Domænet er inspireret af vores P3-projekt om dronedetektion: overvågning af luftrummet, hvor man
vil vide *hvad* der er på et billede af himlen (fugle, fly) og have en menneskelæsbar opsummering.
Fokus er ikke modellerne (vi bruger fortrænede torchvision- og Hugging Face-modeller), men
**systemet omkring dem**: API-design, samtidighed, autentificering, rate limiting, containerisering
og deployment.

**Problemformulering.** Hvordan kan man udvikle og deploye en AI API-server, der (1) tilbyder flere
AI-funktioner via veldefinerede endpoints, (2) kører modellerne lokalt i stedet for at videresende til
en tredjepart, (3) beskytter sig selv mod misbrug og overbelastning, og (4) kan køres reproducerbart
på både en cloud-VM og egen hardware?

# 2. Arkitektur

```
 Klient (skywatch_client.py, A.2-chatbot, curl, openai-SDK)
     │  HTTPS, JSON, Authorization: Bearer sw-…
     ▼
 Reverse proxy (Caddy/Nginx) ── TLS, domæne, body-størrelse, SSE-flush
     │  HTTP 127.0.0.1:8000
     ▼
 ┌──────────────── Docker-container: skywatch ────────────────┐
 │ Uvicorn → FastAPI                                           │
 │   middleware: request-id, timing, log til DB                │
 │   dependencies: require_user → rate_limit                   │
 │   routers: /health /v1/models /v1/image/* /v1/chat/* /v1/usage /v1/admin/*
 │   asyncio.Semaphore(2) → asyncio.to_thread(inference)       │
 │   Model-registry (indlæst én gang i lifespan):             │
 │     EfficientNet-B0, ResNet-18, Faster R-CNN MobileNetV3,   │
 │     Qwen2.5-0.5B-Instruct                                   │
 │ /data (volume) → SQLite: users, api_requests                │
 └─────────────────────────────────────────────────────────────┘
```

## 2.1 Endpoints

| Metode | Sti | Auth | Funktion |
|---|---|---|---|
| GET | `/health` | – | Liveness til Docker `HEALTHCHECK` |
| GET | `/v1/models` | – | Liste over indlæste modeller (id, opgave, parametre) |
| POST | `/v1/image/classify` | ✔ + rate limit | ImageNet-klassifikation, valgfri model, top-k |
| POST | `/v1/image/detect` | ✔ + rate limit | COCO-objektdetektion, tærskel, klassefilter, annoteret billede |
| POST | `/v1/image/describe` | ✔ + rate limit | Pipeline: detektor + klassifikator → LLM-beskrivelse |
| POST | `/v1/chat/completions` | ✔ + rate limit | OpenAI-kompatibel chat med lokal LLM, inkl. SSE-streaming |
| GET | `/v1/usage` | ✔ | Eget forbrug: antal, pr. endpoint/status, resterende kvote |
| POST | `/v1/admin/users` | admin-token | Opret bruger og udsted API-nøgle |

Alle AI-endpoints kører modeller **i containeren**; intet videresendes til OpenAI/Google.

# 3. Implementering og designvalg

## 3.1 API-design
- **Versionering (`/v1`)** via `APIRouter(prefix="/v1")`: en fremtidig `/v2` kan ændre formater uden at bryde eksisterende klienter.
- **POST med JSON og Base64-billeder.** JSON er tekst, så billedbytes Base64-kodes (+33 % størrelse). Klienten skalerer billedet ned til maks. 1280 px før upload, hvilket både sparer båndbredde og ikke koster præcision, fordi modellerne alligevel skalerer til 224–800 px.
- **Pydantic-skemaer** for alle bodies: forkerte typer eller værdier uden for interval (fx `top_k=999`) afvises automatisk med **422** og en præcis fejlbesked – inden der bruges CPU-tid.
- **Chat i OpenAI-format.** `/v1/chat/completions` følger OpenAI's request/response-format, inkl. `stream: true` med `chat.completion.chunk`-events. Konsekvens: vores A.2-chatbot, `openai`-SDK'et og andre eksisterende værktøjer virker uden ændringer – kun base-URL'en skiftes.
- **Fejlkoder med betydning:** 400 (ulæseligt billede), 401 (nøgle), 404 (ukendt model), 413 (for stort billede), 422 (skema), 429 (rate limit, med `Retry-After`), 503 (model slået fra).

## 3.2 Modeller og inferens
- **Indlæsning én gang i `lifespan`.** Alle fire modeller indlæses ved opstart (~28 s på CPU, heraf det meste LLM'en) og deles af alle requests. Pr.-request-indlæsning ville koste sekunder og hundredvis af MB pr. kald.
- **`async`-endpoints + `asyncio.to_thread`.** Inferens er synkron og CPU-tung. Kørt direkte i en `async def` ville den blokere event-loopet, så serveren ikke engang kunne svare på `/health` imens. I en tråd frigives event-loopet, og PyTorch frigiver GIL'en under beregningerne.
- **Semaphore (maks. 2 samtidige inferenser).** Uden begrænsning starter 20 samtidige requests 20 tråde, der kæmper om 6 kerner og RAM; alle bliver langsomme, og en stor model kan løbe tør for hukommelse. Overskydende requests venter i køen i stedet.
- **Streaming af LLM-svar.** `model.generate()` blokerer til hele svaret er færdigt, så den kører i en baggrundstråd med en `TextIteratorStreamer`, og tokens videresendes som Server-Sent Events. Serveren stopper, hvis klienten afbryder (`request.is_disconnected()`).
- **Pipeline-endpoint (`/describe`).** Detektorens fund og klassifikatorens topgæt gives som *fakta* til LLM'en med temperatur 0. En første version med friere prompt fik den lille model (0,5 mia. parametre) til at hallucinere ("a cityscape"); en stram systemprompt ("use ONLY the facts given") løste det i vores tests.
- **Dummy-backend.** `MODEL_BACKEND=dummy` giver samme svartyper uden at indlæse vægte; bruges af de 11 automatiske tests (kører på ~1 s).

## 3.3 Sikkerhed og drift
- **API-nøgler i SQLite, gemt som SHA-256-hash.** Lækker databasen, kan nøglerne ikke bruges. Nøgler udstedes via admin-endpoint (beskyttet af `ADMIN_TOKEN`, sammenlignet med `secrets.compare_digest`) eller CLI'en `python -m app.manage`. Hardcodede nøgler ville kræve redeploy for hver ny bruger og kan ikke spores pr. bruger.
- **Request-log.** En middleware logger *alle* autentificerede requests (også fejl) med endpoint, status, latency og model i `api_requests`, i en `finally`-blok. Det giver `/v1/usage` og driftsstatistik (`python -m app.manage stats`).
- **Sliding-window rate limit pr. bruger.** Antal accepterede requests de sidste 60 s tælles fra loggen; grænsen er en kolonne på brugeren (forskellige "tiers"). Fixed window ville tillade 2× grænsen hen over et minutskifte. Svarene har `X-RateLimit-Limit/Remaining`, og 429 har `Retry-After`. `/v1/usage` tæller ikke med.
- **Input-beskyttelse.** Billeder > 8 MB afvises (413) *før* dekodning; Pillows `MAX_IMAGE_PIXELS` beskytter mod decompression bombs; EXIF-rotation respekteres.
- **SQLite i WAL-mode** så samtidige læsninger (rate limit-tjek) ikke blokeres af skrivninger (log).

## 3.4 Containerisering
- **Multi-stage Dockerfile** på `python:3.13-slim` med CPU-wheels af PyTorch (~200 MB mod ~2,5 GB med CUDA). Lagene er ordnet efter hvor ofte de ændres: torch → requirements → modelvægte → app-kode, så en kodeændring kun genbygger det sidste lag.
- **Modelvægte bages ind** i et separat stadie (`HF_HUB_OFFLINE=1` ved runtime): containeren starter uden netværk, og alle instanser bruger præcis de samme vægte. **Databasen monteres** som volume (`/data`), så brugere og log overlever opgraderinger. **Hemmeligheder** (`ADMIN_TOKEN`) gives via `env_file` ved runtime og er aldrig i image'et.
- Kører som **ikke-root** bruger, med `HEALTHCHECK` mod `/health` og hukommelsesgrænse (4 GB) i compose.
- **GPU-variant** (`Dockerfile.gpu`, `pytorch/pytorch:2.7.1-cuda12.8`) + compose-overlay med NVIDIA-reservation; koden vælger selv `cuda` når den er tilgængelig.

## 3.5 Deployment
⟨Udfyld med det I faktisk gjorde – fx:⟩ Image'et blev pushet til ⟨Docker Hub/GHCR⟩ og kørt på ⟨Hetzner CX22, Ubuntu 24.04⟩
med `docker compose --profile https up -d`. Caddy fungerer som reverse proxy og henter automatisk et Let's Encrypt-certifikat
for ⟨domæne.duckdns.org⟩; containeren er kun bundet til `127.0.0.1`, så al offentlig trafik går gennem TLS.
Cloud-firewallen tillader kun 22, 80 og 443. (Alternativt: Nginx + Certbot som i B.4, eller self-hosting bag WireGuard som i B.5.)

# 4. Resultater

## 4.1 Funktionel validering
Klientprogrammet (`skywatch_client.py demo`) kører alle endpoints og fem forventede fejlscenarier mod serveren.
Lokalt bestod **14/14** trin:

| Trin | Resultat |
|---|---|
| classify (EfficientNet-B0), fugle over hav | pelican 31,5 %, goose 26,6 %, crane 17,7 % – 63 ms |
| classify (ResNet-18), samme billede | pelican 38,0 %, seashore 16,1 % – 32 ms |
| detect | 6 × bird, 1 × airplane – 211–261 ms |
| describe | "An object detector has detected six birds and one airplane in the scene, with the pelican as the top guess." – 2,3 s |
| chat / chat stream | korrekte svar; første token efter 0,25 s, hele svaret 3,6 s |
| ingen nøgle / forkert nøgle / ugyldig Base64 / ukendt model / top_k=999 | 401 / 401 / 400 / 404 / 422 som forventet |

Derudover dækker 11 pytest-tests auth, validering, annotation, chat-streaming, admin-API, størrelsesgrænse og rate limit
(præcis 5 × 200 efterfulgt af 429 med `Retry-After`). ⟨Tilføj: samme demo kørt fra en anden computer mod den offentlige HTTPS-URL.⟩

![Detektion på testbilledet. Den nederste fugl klassificeres som "airplane" (0,88).](annotated_birds.jpg)

## 4.2 Ydelse (CPU, lokal)

| Endpoint | Samtidighed | p50 | p95 | Throughput |
|---|---|---|---|---|
| classify | 1 | 29 ms | 34 ms | 33,2 req/s |
| classify | 4 | 67 ms | 82 ms | 56,3 req/s |
| detect | 1 | 223 ms | 243 ms | 4,5 req/s |
| detect | 4 | 780 ms | 808 ms | 5,2 req/s |

Med 4 samtidige klienter stiger throughput for klassifikation 70 %, fordi semaphoren tillader to inferenser parallelt og
netværk/dekodning overlapper. For detektion stiger throughput kun 16 %, mens latency næsten firedobles: detektoren er
beregningsbunden og udnytter allerede CPU'en, så ekstra requests bare står i kø. Det bekræfter pointen fra modul B.1:
**CPU'en er flaskehalsen**, og den naturlige næste skalering er en GPU (Dockerfile.gpu) – ikke flere tråde.
⟨Tilføj GPU-tal hvis I har adgang: samme `bench` mod GPU-containeren.⟩

## 4.3 Observationer
- **Fejldetektion fugl → fly.** COCO-detektoren kalder en fjern fugl for "airplane" med 0,88 sikkerhed. Små, mørke silhuetter mod himlen ligner hinanden – præcis det problem vores P3-projekt (droner vs. fugle) handler om. En generel COCO-model er ikke nok til dette domæne; API-designet gør det dog let at udskifte detektoren med en specialtrænet model uden at ændre klienter.
- **ImageNet har ingen "brætspil"-klasse**, så et brætspil bliver til "jigsaw puzzle" (48 %). Fornuftigt givet klasserne, men en påmindelse om at modellens label-rum begrænser hvad API'et kan svare.
- **Lille LLM = stram prompt.** Med fakta og temperatur 0 blev beskrivelserne korrekte; med fri prompt hallucinerede modellen.

# 5. Konklusion og refleksion

Vi har bygget en AI API-server med fire lokale modeller bag otte endpoints, OpenAI-kompatibel chat med streaming,
database-baserede API-nøgler, per-bruger sliding-window rate limiting og request-logging, pakket i en reproducerbar
container med indbyggede vægte og deployet ⟨på …⟩ bag en reverse proxy med HTTPS. Alle tre bonusretninger er dækket
(database/rate limit, GPU-image, offentlig HTTPS).

**Refleksion.** Det sværeste var ikke modellerne, men alt omkring dem: at undgå at blokere event-loopet, at begrænse
samtidighed så serveren ikke overbelastes, og at vælge hvad der skal bages ind i image'et (kode, vægte) versus monteres
(database) versus gives ved runtime (hemmeligheder).

**Begrænsninger og videre arbejde.**
- SQLite og én Uvicorn-worker passer til én maskine. Ved flere instanser skal rate limiting flyttes til Redis eller PostgreSQL, så alle instanser deler tællere, og en load balancer fordele trafikken.
- Rate limiting tæller requests, ikke beregningsomkostning – en `/describe` (3 modeller, ~2 s) koster det samme som en `/classify` (30 ms). En token-/vægtet kvote ville være mere fair.
- Request-loggen for streaming-svar måler tid til første byte, ikke hele svaret.
- Detektoren bør erstattes af en domænespecifik model (fx vores P3-dronedetektor).

# Referencer
1. Y. Lin, *AI-systemer og infrastruktur* – kursusblog, blog.yanlincs.com/ai-system/ (moduler A.1–B.5), 2026.
2. FastAPI-dokumentation, fastapi.tiangolo.com.
3. PyTorch/torchvision model zoo: EfficientNet-B0, ResNet-18, Faster R-CNN MobileNetV3-Large FPN, pytorch.org/vision.
4. Qwen Team, *Qwen2.5-0.5B-Instruct*, huggingface.co/Qwen/Qwen2.5-0.5B-Instruct.
5. Docker-dokumentation, docs.docker.com; Caddy-dokumentation, caddyserver.com.
