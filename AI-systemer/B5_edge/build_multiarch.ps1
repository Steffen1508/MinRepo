# Byg ét image-tag der virker på både x86-64 (PC/cloud) og ARM64 (Raspberry Pi 5, Jetson, Apple Silicon).
# Docker vælger automatisk den rigtige variant ved docker pull (manifest list).
#   .\build_multiarch.ps1 -Image steffen/ai-server:a4
param([Parameter(Mandatory = $true)][string]$Image)
$root = Resolve-Path "$PSScriptRoot\.."

docker buildx create --name multi --use 2>$null   # builder med QEMU-emulering (findes i Docker Desktop)
docker buildx build `
    --platform linux/amd64,linux/arm64 `
    -t $Image `
    -f "$root\B3_ai_container\Dockerfile" `
    --push `
    "$root\A4_ai_server"

docker buildx imagetools inspect $Image   # viser én manifest-liste med begge arkitekturer
