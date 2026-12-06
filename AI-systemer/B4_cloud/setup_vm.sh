#!/usr/bin/env bash
# Sætter en frisk Ubuntu 24.04-VM op til at køre AI-serveren.
#   sudo bash setup_vm.sh <image>        fx  sudo bash setup_vm.sh steffen/ai-server:a4
set -euo pipefail
IMAGE="${1:?Angiv image, fx brugernavn/ai-server:a4}"
APP_USER="${SUDO_USER:-ubuntu}"

echo "==> Opdaterer systemet"
apt-get update && apt-get upgrade -y

echo "==> Installerer Docker (officiel apt-repo)"
apt-get install -y ca-certificates curl
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
  > /etc/apt/sources.list.d/docker.list
apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
id "$APP_USER" &>/dev/null && usermod -aG docker "$APP_USER"   # NB: docker-gruppen = reelt root-adgang

echo "==> Host-firewall (UFW) – kun SSH, HTTP, HTTPS"
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable

echo "==> Starter containeren"
docker pull "$IMAGE"
docker rm -f ai-server 2>/dev/null || true
docker run -d --name ai-server --restart unless-stopped \
  -p 127.0.0.1:8000:8000 -v ai-data:/data "$IMAGE"

sleep 5
docker ps --filter name=ai-server
curl -fsS http://127.0.0.1:8000/v1/hello && echo -e "\n==> Serveren svarer lokalt. Næste: Nginx + Certbot (se README)."
