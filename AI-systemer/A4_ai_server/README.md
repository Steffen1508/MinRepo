# Modul A.4 – Implementing AI-enabled API Servers

**Opgave:** "Bring Your AI API Server to Life" – A.3-serveren med en rigtig model. Alle 3 udvidelser er lavet.

```powershell
cd A4_ai_server
..\.venv\Scripts\python create_user.py alice bob          # printer API-nøgler (gemmes kun som hash)
..\.venv\Scripts\fastapi dev main.py
# ny terminal:
..\.venv\Scripts\python classify_client.py ..\assets\sky_birds.jpg --key sk-...
..\.venv\Scripts\python classify_client.py ..\assets\sky_birds.jpg --key sk-... --burst 7   # -> 429
..\.venv\Scripts\python classify_client.py --usage --key sk-...
```

## Testet output (CPU, i7/Windows)

```
[1] 200  resnet18@cpu 66.6 ms  ->  menu (14.4%), jigsaw puzzle (10.3%), packet (9.5%)     <- brætspil-billede
[1] 401  Mangler API-nøgle (Authorization: Bearer <nøgle>)
[1] 401  Ugyldig API-nøgle
[1] 200  resnet18@cpu 17.8 ms  ->  pelican (38.2%), seashore (16.2%), vulture (7.8%)       <- fugle over havet
...
[5] 429  Rate limit: maks 5 requests pr. 60s  Retry-After=59
```
(Første request er langsommere = warm-up. "jigsaw puzzle" for et brætspil og "pelican/seashore" for fugle over havet
er fornuftige ImageNet-gæt – ImageNet har ingen "brætspil"-klasse.)

## Designvalg

| Valg | Hvorfor |
|---|---|
| `lifespan` indlæser modellen | At loade vægte tager ~1 s og 45 MB RAM. Gøres det pr. request, bliver alt langsomt. Loggen viser "ResNet-18 indlæst" præcis én gang. |
| `async def` + `asyncio.to_thread` | Inference er CPU-tungt og synkront. Kørt direkte i en `async`-funktion ville den blokere event-loopet, så *ingen* andre requests (heller ikke `/hello`) blev besvaret imens. |
| Nøgler i SQLite som SHA-256 | Hardcodede nøgler kræver genstart/redeploy for at tilføje brugere og kan ikke spores pr. bruger. Hash = lækket DB afslører ikke nøglerne. |
| Logging i middleware med `finally` | Også fejlende requests (429, 500) logges med endpoint, status, latency, tidspunkt. |
| Sliding window | Fixed window (nulstil hvert minut) tillader 2× grænsen hen over et minutskifte (5 kl. 12:00:59 + 5 kl. 12:01:00). Sliding window kigger altid på de sidste 60 s. Pris: én DB-forespørgsel pr. request. |
| `/v1/usage` ikke rate-limited | At tjekke sit forbrug skal ikke bruge af kvoten. |
| `Retry-After`-header på 429 | Klienten ved præcis hvor længe den skal vente. |

## Udvidelse 3 – LLM-streaming

```powershell
$env:ENABLE_LLM="1"; ..\.venv\Scripts\fastapi dev main.py     # henter Qwen2.5-0.5B-Instruct (~1 GB) første gang
..\.venv\Scripts\python ..\A2_cli_chatbot\chatbot.py "Hvad er en GPU?" --protocol course --base-url http://127.0.0.1:8000/v1 --stream --key-env AI_API_KEY
```
`TextIteratorStreamer` + `generate()` i en tråd → tokens forwardes som SSE efterhånden som modellen laver dem.
