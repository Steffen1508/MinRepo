# Modul B.2 – Container Fundamentals

**Opgave:** "Run the Client in a Container" – kør A.2-chatbotten i en `python:3.13-slim`-container.

Installér først **Docker Desktop** (Windows): https://docs.docker.com/desktop/setup/install/windows-install/
(WSL 2-backend). Tjek med `docker version`.

## Trin for trin (PowerShell, fra `AI-systemer\A2_cli_chatbot`)

```powershell
docker pull python:3.13-slim
docker images                                    # python  3.13-slim  ~120 MB
```

Interaktivt (som i opgaven):

```powershell
docker run -it -v "${PWD}:/app" -e GEMINI_API_KEY=$env:GEMINI_API_KEY python:3.13-slim bash
# inde i containeren:
pip install requests python-dotenv
python /app/chatbot.py "Hej fra en container"
exit
```

| Flag | Betydning |
|---|---|
| `-it` | interaktiv + terminal (så vi får en shell) |
| `-v "${PWD}:/app"` | bind mount: værtens mappe ses som `/app` i containeren – ingen kopiering |
| `-e NAVN=værdi` | miljøvariabel → nøglen kommer ind ved runtime og bages **ikke** ind i et image |

## Udvidelse 1 – one-shot med `--rm`

```powershell
docker run --rm -v "${PWD}:/app" -e GEMINI_API_KEY=$env:GEMINI_API_KEY python:3.13-slim `
  sh -c "pip install -q requests python-dotenv && python /app/chatbot.py 'Hvad er en container?'"
```
`--rm` sletter containeren når den stopper, så `docker ps -a` ikke fyldes op. Scriptet `run_client.ps1` gør det samme.

## Udvidelse 2 – alpine vs slim

```powershell
docker pull python:3.13-alpine
docker images python                             # alpine ~45 MB vs slim ~120 MB
.\run_client.ps1 -Image python:3.13-alpine "Virker alpine?"
```
Alpine bruger **musl** i stedet for glibc. Rene Python-pakker som `requests` virker fint, men pakker med
C-extensions (numpy, torch) har ofte ingen færdige wheels til musl → lange builds eller fejl. Derfor bruger
kurset `-slim` til AI-serveren.

## Udvidelse 3 – stats og inspect

```powershell
docker run -d --name sleeper python:3.13-slim sleep 600
docker stats --no-stream                         # CPU %, MEM USAGE / LIMIT, NET I/O
docker inspect sleeper --format "{{json .Config.Env}}"
docker inspect sleeper --format "{{.State.Status}} {{.NetworkSettings.IPAddress}}"
docker rm -f sleeper
```

## Image vs. container (til eksamen)
- **Image** = read-only skabelon bygget af lag (layers). **Container** = kørende instans + ét tyndt skrivbart lag.
- Skriver containeren til en fil fra et read-only lag → **copy-on-write**: filen kopieres op i det skrivbare lag først (OverlayFS).
- 10 containere af samme image deler alle de read-only lag på disken → billigt.
- Containere deler værtens **kerne** (isolation via namespaces, ressourcegrænser via cgroups). En VM har sin egen kerne oven på en hypervisor → tungere, men stærkere isolation.
- Windows/macOS: Docker Desktop kører en lille Linux-VM, fordi Linux-containere kræver en Linux-kerne.
