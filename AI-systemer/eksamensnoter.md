# Eksamensnoter – AI-systemer og infrastruktur

**Format:** 15 min mundtlig. 5 min præsentation af miniprojektet → 10 min om ét af 6 emner (trækkes). 7-trinsskala.
Tip: Forbind altid emnet til jeres eget projekt ("i SkyWatch gjorde vi …"). Det viser forståelse frem for udenadslære.

---

## Disposition: 5-minutters præsentation (SkyWatch AI API)

| Tid | Indhold | Vis |
|---|---|---|
| 0:00–0:45 | **Problem:** modeller er bare vægte. Vi har bygget systemet omkring dem: lokale modeller bag et API i en container, som andre kan bruge. Domænet er luftrumsovervågning (P3). | Titel + arkitekturdiagram |
| 0:45–2:00 | **Arkitektur:** klient → HTTPS/Caddy → FastAPI i Docker → 4 modeller indlæst i lifespan, SQLite på volume. Gennemgå de 8 endpoints. | Diagram, `/docs` |
| 2:00–3:15 | **Designvalg:** `to_thread` + semaphore, OpenAI-kompatibel chat (A.2-klienten virker), hashede nøgler, sliding-window rate limit, vægte bagt ind og DB monteret. | Kodeudsnit |
| 3:15–4:30 | **Live demo / resultater:** `skywatch_client.py demo` (14/14), annoteret billede (fugl → "airplane"), bench-tabel (classify 33→56 req/s, detect er CPU-bundet). | Terminal + billede |
| 4:30–5:00 | **Refleksion:** CPU er flaskehalsen → GPU. SQLite → Redis/Postgres ved flere instanser. Domænespecifik detektor. | Én slide |

Hav en backup klar: et screenshot af demoen, hvis netværket fejler.

---

## Emne 1 – Interaktion med AI-systemer (A.1–A.2)

**Kernebegreber**
- **API:** en kontrakt mellem programmer. Web-API = HTTP + JSON. Klient-server, stateless: hver request bærer alt (nøgle, hele samtalehistorikken).
- **HTTP-request** består af metode (GET = læs, POST = send data/udfør), URL (base + sti + query), headers (`Authorization: Bearer …`, `Content-Type: application/json`) og body.
- **Response** består af en statuskode, headers og body.

| Statuskoder | Betydning |
|---|---|
| 2xx | OK |
| 400 | Dårligt input |
| 401 | Ingen/forkert nøgle |
| 403 | Ingen adgang |
| 404 | Findes ikke |
| 422 | Valideringsfejl |
| 429 | Rate limit (`Retry-After`) |
| 5xx | Serverfejl → giv evt. et retry med backoff |

- **Autentificering:** API-nøgler hører i miljøvariable/`.env` (ikke i koden eller git). Bearer-token i headeren.
- **Proprietære vs. OpenAI-kompatible formater:** Gemini har sit eget `generateContent`, men også et OpenAI-kompatibelt endpoint. Kompatibilitet betyder, at samme klient kan bruges mod mange udbydere (og mod vores egen server).
- **Billeder i JSON:** Base64 (+33 % størrelse), som data-URL `data:image/jpeg;base64,…`. Skalér ned før upload.
- **Streaming (SSE):** `stream: true` → serveren sender `data: {...}\n\n`-events, efterhånden som tokens genereres, og slutter med `data: [DONE]`. Det giver lavere oplevet latency (tid til første token). Klienten bruger `requests.post(..., stream=True)` + `iter_lines()`.
- **Tokens og pris:** man betaler pr. input- og output-token. `usage` står i svaret. Kontekstvinduet er begrænset.
- **Robust klient:** timeout, fang `ConnectionError`/`Timeout`, oversæt statuskoder til forståelige beskeder, retry med eksponentiel backoff på 429/5xx (ikke på 400/401).

**Eget arbejde:** A1 `experiments.py` (6 eksperimenter: korrekt, forkert nøgle, manglende felt, …) og A2 `chatbot.py` (to protokoller, billeder, streaming, REPL med historik). Chatbotten virker uændret mod SkyWatch `/v1/chat/completions`.

**Mulige spørgsmål:** Hvorfor er HTTP stateless, og hvordan husker en chatbot så samtalen? (Klienten sender hele historikken hver gang.) Forskel på 401 og 403? Hvorfor streaming? Hvorfor ikke hardcode nøglen?

---

## Emne 2 – Byg AI-servere (A.3–A.4)

**Kernebegreber**
- **FastAPI:** dekoratorer `@app.get/post`. Path- og query-parametre og body via **Pydantic** giver automatisk validering (422) og automatisk OpenAPI-dokumentation (`/docs`). Uvicorn er ASGI-serveren.
- **Routere og versionering:** `APIRouter(prefix="/v1")`.
- **Indlæs modellen én gang:** `lifespan`-kontekst ved opstart, ikke pr. request (sekunder og hukommelse).
- **async og blokerende kode:** event-loopet er én tråd. Tung, synkron inferens i en `async def` blokerer *alle* requests. Løsning: `await asyncio.to_thread(model, x)` (eller en `def`-endpoint, som FastAPI selv kører i en threadpool). PyTorch frigiver GIL under beregning.
- **Samtidighedsbegrænsning:** `asyncio.Semaphore(N)` forhindrer, at 20 requests kæmper om CPU/GPU-RAM.
- **Streaming fra en server:** `StreamingResponse(generator, media_type="text/event-stream")`. LLM `generate()` kører i en tråd med `TextIteratorStreamer`. Tjek `request.is_disconnected()`.
- **Autentificering:** `HTTPBearer` som dependency. Nøgler gemmes som **hash** (SHA-256) i en database, så de ikke kan bruges, hvis DB'en lækker. Det giver brugere pr. nøgle, deaktivering og sporing.
- **Rate limiting:**

  | Variant | Egenskab |
  |---|---|
  | Fixed window | Simpel, men tillader 2× grænsen over et vinduesskifte |
  | Sliding window | Tæl requests de sidste 60 s – præcist |
  | Token bucket | Tillader bursts |

  Ved overskridelse svares 429 + `Retry-After`. Ved flere instanser skal tællerne deles (Redis).
- **Middleware:** kører rundt om hver request. Bruges til logging, timing, request-ID og headers.
- **Logging/usage:** gem endpoint, status, latency og bruger i DB'en, så de danner grundlag for `/v1/usage`, fakturering og fejlsøgning.

**Eget arbejde:**
- **A3:** 5 endpoints + middleware.
- **A4:** ResNet-18, nøgler, sliding window (testet: 4 × 200 → 429 Retry-After 59).
- **SkyWatch:**
  - Dependency-kæde `require_user → rate_limit` med per-bruger-grænse.
  - Semaphore(2) og en OpenAI-kompatibel chat.
  - Fejlkoder 400/401/404/413/422/429/503.
  - 11 pytest-tests med en dummy-backend.

**Mulige spørgsmål:** Hvad sker der, hvis man kalder modellen direkte i en `async def`? Hvorfor hashe nøgler? Fixed vs. sliding window? Hvordan skalerer man rate limiting til flere servere?

---

## Emne 3 – Hardware (B.1)

**Kernebegreber**
- **CPU:** få (6–64), stærke, fleksible kerner, god til kontrolflow og lav latency ved små batch. **GPU:** tusindvis af simple kerner (SIMT), god til massivt parallelle matrixoperationer. NN = mest matrix-multiplikationer → GPU.
- **Hukommelse:**
  - VRAM-krav ≈ parametre × bytes pr. parameter (fp32 = 4, fp16/bf16 = 2, int8 = 1, int4 = 0,5) + aktiveringer + KV-cache.
  - Eksempel: en 7B-model i fp16 fylder ≈ 14 GB.
  - Ofte er **hukommelsesbåndbredde** flaskehalsen (LLM-decode er memory-bound), ikke FLOPS.
- **Batching:** større batch giver højere throughput (bedre udnyttelse), men højere latency pr. request. En trade-off mellem en interaktiv tjeneste og offline-behandling.
- **Latency vs. throughput:** ms pr. request vs. requests/s.
- **Måling:** warm-up (første kald er langsomt pga. allokering/JIT/cuDNN-autotune), `torch.cuda.synchronize()` før tidtagning (GPU-kald er asynkrone), gentag og tag median, `torch.no_grad()`/`inference_mode()`.
- **Specialiseret hardware:** TPU (Google), NPU'er i telefoner/laptops, Apple Silicon (unified memory), Tensor Cores. Kvantisering (int8/int4) er afgørende på edge.
- **CUDA-kompatibilitet:** driver ≥ CUDA-version i PyTorch-wheelet. RTX 50 (Blackwell, sm_120) kræver cu128+.

**Eget arbejde (B1 benchmark, CPU Ryzen 6 tråde):**
- ResNet-18: 15 ms (batch 1) → 351 ms (batch 32), dvs. 11 ms pr. billede. Batching hjælper selv på CPU.
- ViT-B/16 (86 M parametre) ≈ ResNet-152 (60 M) i tid. FLOPS, ikke parametre, bestemmer hastigheden.
- SkyWatch-bench: classify 33 → 56 req/s med 4 samtidige, mens detect kun 4,5 → 5,2 req/s. Detect er beregningsbunden, så næste skridt er en GPU.

**Mulige spørgsmål:** Hvorfor er GPU'er hurtigere til deep learning? Hvor meget VRAM kræver model X? Hvorfor warm-up og synchronize? Hvornår giver CPU-inferens mening? (Små modeller, lav trafik, pris, edge.)

---

## Emne 4 – Containere (B.2–B.3)

**Kernebegreber**
- **Problemet:** "virker på min maskine". Afhængigheder, Python-version, systembiblioteker.
- **Container vs. VM:**

  | | Container | VM |
  |---|---|---|
  | Kernel | Deler værtens kernel (Linux namespaces = isolation, cgroups = ressourcegrænser) | Egen kernel og OS |
  | Start | Sekunder | Tungere |
  | Isolation | Svagere | Stærkere |

- **Image vs. container:** image = skrivebeskyttet skabelon (lag). Container = kørende instans med et skrivbart lag. **Registry** = Docker Hub/GHCR.
- **Dockerfile:** `FROM`, `WORKDIR`, `COPY`, `RUN`, `ENV`, `EXPOSE`, `CMD`. Hver instruktion giver et lag, og lag caches. Rækkefølge: det, der sjældent ændres, først (`COPY requirements.txt` → `pip install` → `COPY .`).
- **Mindre images:** `-slim` (glibc, wheels virker) frem for `alpine` (musl → PyTorch-wheels virker ikke, kompilering). Brug `--no-cache-dir`, multi-stage builds og `.dockerignore`.
- **Data og konfiguration:**

  | Hvad | Hvor |
  |---|---|
  | Kode og modelvægte | Ind i image'et (reproducerbart, offline) |
  | Database og uploads | **Volume** (overlever genstart/opgradering) |
  | Hemmeligheder | Miljøvariable / `env_file` ved runtime – aldrig i image'et (lag kan inspiceres) |

- **Netværk:** `-p 127.0.0.1:8000:8000`. Serveren skal binde `0.0.0.0` *inde i* containeren.
- **Docker Compose:** flere services (api + reverse proxy) deklarativt, med volumes, env og profiles.
- **Sikkerhed og drift:** non-root `USER`, `HEALTHCHECK`, `--memory`-grænse, `restart: unless-stopped`.
- **AI-specifikt:**
  - CPU-wheel af torch fylder ~200 MB mod ~2,5 GB med CUDA.
  - GPU kræver NVIDIA Container Toolkit + `--gpus all` (compose: `deploy.resources.reservations.devices`).
  - Base-image `pytorch/pytorch:…-cuda12.8`. Containeren medbringer CUDA-runtime, mens værten kun skal have driveren.

**Eget arbejde:**
- **B3:** Dockerfile til A4 (vægte bagt ind, non-root, volume `/data`), Dockerfile.gpu.
- **SkyWatch:** multi-stage (base → weights → runtime), `HF_HUB_OFFLINE=1`, HEALTHCHECK, compose med 4 GB-grænse og Caddy-profil.

**Mulige spørgsmål:** Container vs. VM? Hvorfor betyder lagrækkefølgen noget? Hvad hører hjemme i image'et vs. volume vs. env? Hvorfor ikke alpine til PyTorch? Hvordan får en container adgang til GPU'en?

---

## Emne 5 – Cloud (B.4)

**Kernebegreber**
- **Servicemodeller:**

  | Model | Hvad du får | Eksempler |
  |---|---|---|
  | IaaS | VM'er: du styrer OS | Hetzner, EC2 |
  | PaaS | Du giver kode/container | Cloud Run, Render |
  | SaaS | Færdig tjeneste | – |

  Desuden managed AI-API'er (OpenAI, Gemini) og GPU-cloud (RunPod, Lambda). Trade-off: kontrol vs. bekvemmelighed vs. pris.
- **Pris:** betal pr. time. Stop GPU-VM'er, når de ikke bruges. Egress koster. Reserved/spot er billigere.
- **Opsætning af en VM:** SSH med nøgle (deaktivér password-login), opdatér, installér Docker, firewall (UFW/cloud-firewall: kun 22, 80, 443).
- **DNS:** domæne → A-record → IP. Gratis via DuckDNS.
- **Reverse proxy (Nginx/Caddy):** terminerer TLS, ét offentligt indgangspunkt (80/443), router til flere apps, sætter grænser (`client_max_body_size`), buffering fra for SSE (`proxy_buffering off`). Appen bindes til `127.0.0.1`, så den ikke kan nås udenom.
- **HTTPS/TLS:** kryptering + autentificering af serveren. Let's Encrypt-certifikater via ACME (HTTP-01-challenge på port 80), Certbot eller Caddy automatisk, fornyelse hver 90. dag. Uden TLS sendes API-nøglen i klartekst.
- **Automatisering:** cloud-init (VM konfigureres ved første boot), Infrastructure as Code (Terraform).
- **Skalering:** vertikal (større VM) vs. horisontal (flere instanser bag en load balancer). Kræver stateless app og delt state (Postgres/Redis).

**Eget arbejde:** B4 `setup_vm.sh`, `nginx-ai-api.conf`, `cloud-init.yaml`, `duckdns-update.sh`. SkyWatch: `docker compose --profile https` med Caddy (auto-TLS, `flush_interval -1` til streaming).

**Mulige spørgsmål:** Hvorfor reverse proxy frem for at eksponere Uvicorn direkte? Hvordan fungerer Let's Encrypt? Hvilke porte skal være åbne? IaaS vs. PaaS for et AI-API? Hvad koster det at køre en GPU 24/7?

---

## Emne 6 – Edge (B.5)

**Kernebegreber**
- **Edge** = beregning tæt på data/brugeren: egen server, Raspberry Pi, Jetson, telefon. Motiver: **latency**, **privatliv** (data forlader ikke stedet), **pris** (ingen timeleje), **offline/robusthed**, båndbredde (video lokalt). Ulemper: begrænset hardware, strøm/køling, egen drift, oppetid, fysisk sikkerhed.
- **Netværk – adgang hjemmefra:** NAT/CGNAT og dynamisk IP gør port forwarding svært. Løsningen er en **tunnel**: WireGuard til en billig cloud-VM med offentlig IP (VM = indgangspunkt, reverse proxy → `10.0.0.2`). Alternativer: Tailscale, Cloudflare Tunnel. `PersistentKeepalive` holder NAT-hullet åbent.
- **Arkitektur (CPU):** x86_64 (amd64) vs. ARM (arm64: Pi, Jetson, Apple Silicon). Images er arkitekturspecifikke, så man bygger multi-arch med `docker buildx --platform linux/amd64,linux/arm64`.
- **Model-optimering til edge:** kvantisering (int8/int4), mindre modeller (MobileNet, EfficientNet, 0,5B-LLM), ONNX Runtime/TensorRT/llama.cpp.
- **Drift:**
  - `restart: unless-stopped`, healthchecks, overvågning.
  - **Backup – 3-2-1-reglen:** 3 kopier, 2 medier, 1 offsite.
  - SQLite-backup med `.backup` (konsistent, også under skrivning), ikke `cp` af en åben fil.
  - **Test restore**, ellers har man ikke en backup.
- **Hybrid:** edge til let/privat inferens, cloud til tunge modeller og offentlig adgang.

**Eget arbejde:** B5 WireGuard-konfigurationer (VM 10.0.0.1 ↔ enhed 10.0.0.2), `build_multiarch.ps1`, `backup_sqlite.sh` (+ integritetstjek, rotation, restic), `restore_test.sh`, `compare_latency.py`. SkyWatch bruger allerede små modeller (MobileNetV3-detektor, 0,5B LLM), som er egnede til edge.

**Mulige spørgsmål:** Hvornår edge frem for cloud? Hvordan gør man en server bag NAT tilgængelig? Hvorfor multi-arch images? Hvad er 3-2-1? Hvorfor ikke bare kopiere SQLite-filen?

---

## Tværgående "store" pointer (godt at nævne uanset emne)
1. **Systemet omkring modellen er det svære:** samtidighed, sikkerhed, reproducerbarhed, drift.
2. **Trade-offs:** latency vs. throughput, kontrol vs. bekvemmelighed, pris vs. ydelse, edge vs. cloud.
3. **Mål, gæt ikke:** vores benchmarks viste, at detect er CPU-bundet. Den konklusion kom fra tal.
4. **Standardformater:** OpenAI-kompatibelt API, Docker-images og HTTPS gør, at komponenter kan udskiftes.
