# Modul B.3 – Building AI-enabled Containers

**Opgave:** "Containerize Your AI API Server" – Dockerfile til A.4-serveren. Alle 4 udvidelser er dækket.

Alle kommandoer køres fra `AI-systemer\`.

## Byg og kør

```powershell
docker build -t ai-server:a4 -f B3_ai_container/Dockerfile A4_ai_server
docker run -d --name ai-server -p 8000:8000 -v ai-data:/data ai-server:a4
docker logs -f ai-server                                   # "ResNet-18 indlæst ..." – ingen "Downloading"
docker exec ai-server python create_user.py alice          # opret bruger INDE i containeren
.\.venv\Scripts\python A4_ai_server\classify_client.py assets\sky_birds.jpg --key sk-...
```

Byggeloggen viser ét trin pr. instruktion. Ændrer man kun `main.py` og bygger igen, står der `CACHED`
ved alle trin undtagen `COPY . .` → rebuild tager sekunder, ikke minutter.

## Dockerfile-valg

| Instruktion | Hvorfor |
|---|---|
| `FROM python:3.13-slim` | Lille base; fuld `python:3.13` er ~1 GB med compilere vi ikke skal bruge |
| torch fra `/whl/cpu` | CPU-wheel ~200 MB vs ~2.5 GB med CUDA-biblioteker |
| `requirements.txt` kopieres før koden | Lag-caching: afhængigheder geninstalleres kun når requirements ændres |
| `--no-cache-dir` | pip's download-cache ville ellers ligge i laget for evigt |
| Vægte hentes i `RUN` | Udv. 1: indbygget i image → hurtig opstart, virker offline, samme vægte overalt |
| `USER appuser` | Mindre skade hvis serveren kompromitteres |
| `--host 0.0.0.0` | Port-mapping sender trafik til containerens netværksinterface, ikke til dens loopback |
| `Dockerfile.dockerignore` | Build-context sendes som tarball til daemonen; `.venv`, `.git`, DB og `.env` (hemmeligheder!) holdes ude |

**Bage ind vs. montere:** kode og modelvægte *bages ind* (de hører til en bestemt version af appen).
Databasen *monteres* som volume (data skal overleve at containeren slettes/opgraderes). Hemmeligheder
gives som `-e`/`--env-file` ved runtime – aldrig i image, for alle der kan pulle image'et kan læse dem.

## Udv. 2 – data overlever via volume

```powershell
docker exec ai-server python create_user.py carol
docker rm -f ai-server
docker run -d --name ai-server -p 8000:8000 -v ai-data:/data ai-server:a4
.\.venv\Scripts\python A4_ai_server\classify_client.py --usage --key <carols nøgle>   # virker stadig
```
(Bind mount til en værtsmappe virker også: `-v "${PWD}\data:/data"`.)

## Udv. 3 – GPU

```powershell
docker build -t ai-server:a4-gpu -f B3_ai_container/Dockerfile.gpu A4_ai_server
docker run -d --name ai-gpu --gpus all -p 8001:8000 -v ai-data:/data ai-server:a4-gpu
docker exec ai-gpu nvidia-smi
```
Svaret fra `/v1/classify` indeholder `"device": "cuda"` og `inference_ms`, så CPU vs GPU kan sammenlignes direkte.

## Udv. 4 – push til registry

```powershell
docker login                                             # Docker Hub
docker tag ai-server:a4 <brugernavn>/ai-server:a4
docker push <brugernavn>/ai-server:a4
# på en anden maskine:
docker run -d -p 8000:8000 -v ai-data:/data <brugernavn>/ai-server:a4
```
GHCR: `docker login ghcr.io -u <github-bruger>` (token med `write:packages`), tag som `ghcr.io/<bruger>/ai-server:a4`.

Navneformat: `[registry/]namespace/repo:tag` – uden registry antages Docker Hub, uden tag antages `latest`
(undgå `latest` i projekter: det er ikke reproducerbart).
