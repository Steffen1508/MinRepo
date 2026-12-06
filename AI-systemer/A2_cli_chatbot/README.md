# Modul A.2 – Interacting with APIs in Python

**Opgave:** "A Command Line Chatbot" – Python-program der tager et spørgsmål, sender det til en
AI-chat-API og printer svaret. Alle tre udvidelser er lavet.

```powershell
cd A2_cli_chatbot
..\.venv\Scripts\python chatbot.py "Hvad er en GPU?"            # argument
"Hvad er en port?" | ..\.venv\Scripts\python chatbot.py         # stdin
..\.venv\Scripts\python chatbot.py "Beskriv billedet" --image ..\assets\cat.jpg
..\.venv\Scripts\python chatbot.py "Fortæl en kort historie" --stream
..\.venv\Scripts\python chatbot.py --repl                       # samtale med historik (bonus)
```

## Krav → implementering

| Krav | Hvor |
|---|---|
| Nøgle fra miljøvariabel | `os.getenv(args.key_env)` + `python-dotenv` læser `../.env` (som er i `.gitignore`) |
| Spørgsmål som argument eller stdin | `argparse` positional / `sys.stdin.readline()` |
| POST til chat-API | `requests.post(url, headers=..., json=body, timeout=...)` |
| Parse svar | `data["choices"][0]["message"]["content"]` |
| Fejlhåndtering | `post()`: `Timeout`, `ConnectionError`, `RequestException` + oversættelse af 400/401/403/404/422/429/5xx |
| Udv. 1: fremprovokér fejl | se nedenfor |
| Udv. 2: `--image` | Pillow skalerer ned → JPEG → Base64 → data-URL i `image_url` |
| Udv. 3: `--stream` | `"stream": true`, `stream=True`, `iter_lines()`, parse `data: ...` indtil `[DONE]` |

## Udvidelse 1 – fremprovokér fejlene

```powershell
$env:BAD="invalid-key"; ..\.venv\Scripts\python chatbot.py "hej" --key-env BAD         # -> HTTP 400/401
..\.venv\Scripts\python chatbot.py "hej" --model findes-ikke                            # -> HTTP 404
..\.venv\Scripts\python chatbot.py "hej" --base-url http://10.255.255.1 --timeout 3      # -> Timeout
..\.venv\Scripts\python chatbot.py "hej" --base-url http://127.0.0.1:9                   # -> ConnectionError
```
Træk netkablet / slå WiFi fra midt i et `--stream`-svar → `ConnectionError` fanges og vises pænt.

## Hvorfor `requests` frem for udbyderens SDK?
SDK'et (`openai`, `google-genai`) skjuler HTTP. Med `requests` ser man præcis hvad der sendes:
URL, headers, JSON-body, status-kode. Når man forstår det, kan man tale med *enhver* API –
også den vi selv bygger i A.3. Derfor har klienten `--protocol course` og `--base-url`.

## Streaming vs. almindelig request
Almindelig: ét request → vent til hele svaret er genereret → ét response.
SSE: samme HTTP-forbindelse holdes åben, serveren skriver `data: ...\n\n` events løbende →
brugeren ser første ord efter få hundrede ms i stedet for at vente på hele svaret (lavere *oplevet* latency).
