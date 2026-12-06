# Kør A.2-chatbotten i en engangs-container.
#   .\run_client.ps1 "Hvad er Docker?"
#   .\run_client.ps1 -Image python:3.13-alpine "Virker alpine?"
param(
    [Parameter(Mandatory = $true, Position = 0)][string]$Question,
    [string]$Image = "python:3.13-slim"
)
$clientDir = Resolve-Path "$PSScriptRoot\..\A2_cli_chatbot"
$envFile = Resolve-Path "$PSScriptRoot\..\.env" -ErrorAction SilentlyContinue
$envArgs = if ($envFile) { @("--env-file", $envFile) } else { @("-e", "GEMINI_API_KEY=$env:GEMINI_API_KEY") }

docker run --rm @envArgs -v "${clientDir}:/app" $Image `
    sh -c "pip install -q --root-user-action=ignore requests python-dotenv pillow && python /app/chatbot.py '$Question'"
