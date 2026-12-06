# Observationer – A.1

## Hvad sker der når jeg trykker "send"?

1. **DNS**: `generativelanguage.googleapis.com` slås op til en IP-adresse (domænet er et menneskevenligt navn for IP'en).
2. **TCP + TLS** til port **443** (standardporten for HTTPS). `curl -v` viser handshake.
3. **HTTP request**: request-linje (`POST /v1beta/models/...:generateContent HTTP/1.1`), headers, body.
4. **HTTP response**: status-linje, headers, body (JSON).

URL'en `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent` består af
**protokol** (`https`) + **domæne** + (implicit port 443) + **sti** (`/v1beta/...`). `v1beta` er API-versionen.

## Eksperimenterne

| Eksperiment | Status | Hvad body siger |
|---|---|---|
| Gyldig request | `200 OK` | `candidates[0].content.parts[0].text` = svaret, `usageMetadata` = tokens, `modelVersion` |
| Andet prompt | `200 OK` | **Samme struktur**, kun indholdet ændres → derfor kan en klient parse svaret generelt |
| Ugyldig nøgle (`invalid-key`) | `400` (Gemini svarer `INVALID_ARGUMENT: API key not valid`) – andre udbydere svarer `401 Unauthorized` | Fejl-objekt med `code`, `message`, `status` |
| Manglende felt | `400 Bad Request` | Beskriver hvilket felt der er ukendt/mangler |
| Ødelagt JSON | `400 Bad Request` | "Invalid JSON payload received" |
| GET /models | `200 OK` | Liste af modeller – GET henter data og har ingen body |

## Pointer til eksamen

- **2xx = succes, 4xx = klientens fejl (min request), 5xx = serverens fejl.** 429 = for mange requests (rate limit).
- Status-koden er det første en klient skal tjekke; body forklarer *hvorfor*.
- **POST** bruges til chat fordi vi *sender data* (prompten) og får et beregnet svar. **GET** henter en ressource (fx modelliste).
- API-nøglen sendes i en **header** (`x-goog-api-key` eller `Authorization: Bearer ...`), aldrig i URL'en (URL'er logges overalt).
- `Content-Type: application/json` fortæller serveren hvordan body skal parses.
- Udbydernes docs viser ofte Python-SDK som standard; skift til **curl** for at se den rå HTTP – SDK'et er bare en wrapper om netop det.
