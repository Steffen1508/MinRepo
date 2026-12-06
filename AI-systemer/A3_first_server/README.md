# Modul A.3 – API Server Fundamentals

**Opgave:** "Your First API Server" – FastAPI-server med hardcodede svar. Alle udvidelser er lavet.

```powershell
cd A3_first_server
..\.venv\Scripts\fastapi dev main.py        # http://127.0.0.1:8000/docs  (interaktiv Swagger UI)
```

I en anden terminal – A.2-klienten peget på vores egen server:

```powershell
cd ..\A2_cli_chatbot
..\.venv\Scripts\python chatbot.py "Hej server" --protocol course --base-url http://127.0.0.1:8000/v1
..\.venv\Scripts\python chatbot.py "Hej server" --protocol course --base-url http://127.0.0.1:8000/v1 --stream
```

Image-info og 422-test:

```powershell
..\.venv\Scripts\python test_requests.py
```

| Krav | Implementering |
|---|---|
| GET `/v1/hello` | `@v1.get("/hello")`, plus `?name=` (query) og `/hello/{name}` (path) |
| POST `/v1/chat` | Pydantic `ChatRequest` – manglende/forkert `message` → **422** med præcis fejlbesked |
| Versionering | `APIRouter(prefix="/v1")` – en `v2` kan lægges ved siden af uden at bryde gamle klienter |
| Udv. 1: Pydantic + 422 | `test_requests.py` sender `{}` og `{"message": 123}` |
| Udv. 2: `/v1/chat/stream` | `StreamingResponse(..., media_type="text/event-stream")`, async generator med `data: ...\n\n` |
| Udv. 3: billede-dimensioner | `/v1/image/info`: Base64 → bytes → Pillow → width/height/format; 400 ved ugyldig Base64 |
| Bonus | Middleware der sætter `X-Process-Time-ms` på alle svar; `X-Served-By` custom header |

**Path vs. query parameter:** path identificerer *hvilken ressource* (`/users/42`), query *filtrerer/justerer*
(`/users?limit=10`). **422 Unprocessable Entity** = JSON'en var gyldig, men passede ikke til skemaet.
