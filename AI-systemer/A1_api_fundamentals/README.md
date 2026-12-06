# Modul A.1 – API Fundamentals

**Opgave:** "Interact with APIs of AI Chatbots" – send rå HTTP-requests til en AI-chat-API
og observer status-koder og response bodies, både når det lykkes og når det fejler.

Udbyder: **Google Gemini** (gratis tier). Nøgle: https://aistudio.google.com/apikey → læg den i `../.env`
som `GEMINI_API_KEY`.

## Filer

| Fil | Indhold |
|---|---|
| `requests.http` | Klar-til-brug requests til VS Code "REST Client" / JetBrains HTTP-client (Postman-alternativ) |
| `curl_examples.ps1` | Samme requests som `curl`, så man ser den rå HTTP |
| `experiments.py` | Kører alle eksperimenter fra opgaven automatisk og printer status-linje, headers og body |
| `observationer.md` | Hvad man ser, og hvorfor (til rapport/eksamen) |

## Kør

```powershell
..\.venv\Scripts\python experiments.py
```

## Anatomien af én request (Gemini, native endpoint)

```
POST https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent
x-goog-api-key: <NØGLE>              <- autentificering (header, ikke i URL'en)
Content-Type: application/json        <- fortæller serveren at body er JSON

{"contents": [{"parts": [{"text": "Hvad er en API?"}]}]}
```

Svaret: `HTTP/1.1 200 OK` + JSON hvor teksten ligger i `candidates[0].content.parts[0].text`
og metadata (tokens brugt, modelversion) ligger i `usageMetadata` og `modelVersion`.

Gemini tilbyder også et **OpenAI-kompatibelt** endpoint
(`/v1beta/openai/chat/completions`, `Authorization: Bearer <NØGLE>`). Det bruger vi fra A.2 og frem,
fordi det betyder at *samme klient* senere kan tale med vores egen server.
