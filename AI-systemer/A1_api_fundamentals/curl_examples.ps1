# Rå HTTP med curl. Kør i PowerShell efter: $env:GEMINI_API_KEY = "<din nøgle>"
# -i viser status-linje + response headers, så man ser HELE svaret.
$host_ = "https://generativelanguage.googleapis.com"
$body = '{"contents":[{"parts":[{"text":"Forklar hvad en API er i en saetning."}]}]}'

Write-Host "`n=== 1) Succes ===" -ForegroundColor Green
curl.exe -i -s -X POST "$host_/v1beta/models/gemini-2.5-flash:generateContent" `
  -H "x-goog-api-key: $env:GEMINI_API_KEY" -H "Content-Type: application/json" -d $body

Write-Host "`n=== 2) Ugyldig noegle ===" -ForegroundColor Yellow
curl.exe -i -s -X POST "$host_/v1beta/models/gemini-2.5-flash:generateContent" `
  -H "x-goog-api-key: invalid-key" -H "Content-Type: application/json" -d $body

Write-Host "`n=== 3) Oedelagt JSON ===" -ForegroundColor Yellow
curl.exe -i -s -X POST "$host_/v1beta/models/gemini-2.5-flash:generateContent" `
  -H "x-goog-api-key: $env:GEMINI_API_KEY" -H "Content-Type: application/json" -d '{"contents": [ {'

Write-Host "`n=== 4) -v viser ogsaa DNS-opslag, TLS-handshake og request-headers ===" -ForegroundColor Cyan
curl.exe -v -s -o NUL "$host_/v1beta/models" -H "x-goog-api-key: $env:GEMINI_API_KEY"
