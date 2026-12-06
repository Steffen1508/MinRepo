# Modul B.4 – Cloud Deployment

**Opgave:** "Deploy Your AI API Server to the Cloud" – kør containeren på en lejet VM, gør den offentlig
med domæne og HTTPS. Alle udvidelser (DuckDNS, Nginx, Certbot, HTTPS-klient) er dækket.

Filer:

| Fil | Indhold |
|---|---|
| `cloud-init.yaml` | Indsæt som "user data" når VM'en oprettes → Docker, UFW og containeren sættes op automatisk |
| `setup_vm.sh` | Samme trin som et script, hvis man hellere vil SSH'e ind og køre det manuelt |
| `nginx-ai-api.conf` | Reverse proxy-konfiguration (port 80 → 127.0.0.1:8000), Certbot tilføjer 443 |
| `duckdns-update.sh` | Opdaterer DuckDNS-A-record (cron hvert 5. minut) |

## 1. Opret VM

Fx **Hetzner CX22** (2 vCPU, 4 GB RAM, 40 GB, ~4 €/md) eller Azure for Students (100 $ kredit).
- Image: **Ubuntu 24.04 LTS**
- SSH-nøgle: `ssh-keygen -t ed25519` lokalt → indsæt `~/.ssh/id_ed25519.pub`
- Cloud-firewall: indgående **22** (SSH), **80** og **443** (HTTP/HTTPS). Port **8000** kun midlertidigt til trin 3 – lukkes når Nginx kører.
- (Valgfrit) user data: indholdet af `cloud-init.yaml` (ret image-navn først).

## 2. Docker på VM'en

```bash
ssh root@<VM_IP>
curl -fsSL https://raw.githubusercontent.com/<din-bruger>/<repo>/main/AI-systemer/B4_cloud/setup_vm.sh -o setup_vm.sh  # eller scp
sudo bash setup_vm.sh <brugernavn>/ai-server:a4
```

## 3. Kør containeren

```bash
docker run -d --name ai-server --restart unless-stopped -p 127.0.0.1:8000:8000 -v ai-data:/data <brugernavn>/ai-server:a4
docker ps && docker logs ai-server
docker exec ai-server python create_user.py alice
```
`--restart unless-stopped` = containeren starter igen efter crash og reboot.
`-p 127.0.0.1:8000:8000` = kun Nginx på samme maskine kan nå den (brug `-p 8000:8000` mens du tester uden Nginx).

Fra din egen PC:
```powershell
.\.venv\Scripts\python A4_ai_server\classify_client.py assets\sky_birds.jpg --base-url http://<VM_IP>:8000/v1 --key sk-...
```

## 4. Domæne (DuckDNS)
1. Log ind på https://www.duckdns.org med GitHub → opret fx `steffen-ai` → sæt IP til VM'ens IP.
2. Tjek: `nslookup steffen-ai.duckdns.org` (Windows) / `dig +short steffen-ai.duckdns.org` → VM_IP.

## 5. Nginx som reverse proxy
```bash
sudo apt install -y nginx
sudo cp nginx-ai-api.conf /etc/nginx/sites-available/ai-api     # ret server_name først
sudo ln -s /etc/nginx/sites-available/ai-api /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
curl http://steffen-ai.duckdns.org/v1/hello
```

## 6. HTTPS med Let's Encrypt
```bash
sudo apt install -y certbot python3-certbot-nginx
sudo ufw allow 80/tcp && sudo ufw allow 443/tcp
sudo certbot --nginx -d steffen-ai.duckdns.org --redirect -m <email> --agree-tos -n
sudo certbot renew --dry-run          # certifikater gælder 90 dage; systemd-timer fornyer automatisk
```
Certbot beviser over for Let's Encrypt at vi styrer domænet (HTTP-01: en token-fil serveres under
`/.well-known/acme-challenge/`), og indsætter `listen 443 ssl` + certifikatstier i Nginx-konfigurationen.

## 7. Klienten over HTTPS
```powershell
.\.venv\Scripts\python A4_ai_server\classify_client.py assets\sky_birds.jpg --base-url https://steffen-ai.duckdns.org/v1 --key sk-...
```

## Hvorfor sådan? (eksamen)
- **Cloud = andres computere vi lejer.** Virtualisering (hypervisor) deler én fysisk server i mange VM'er → udbyderen kan sælge ledig kapacitet (Amazon 2006).
- **Plain VM frem for Cloud Run/Lambda:** fast pris (ingen "serverless horror"-regninger ved trafikspidser), vi forstår hele stakken, intet vendor lock-in – samme `docker run` virker hos alle udbydere.
- **Hvorfor ikke bare IP'en?** IP'er skifter når VM'en genskabes, er umulige at huske, og Let's Encrypt udsteder ikke certifikater til rene IP'er (i praksis) → DNS A-record.
- **Hvorfor HTTPS?** Uden TLS sendes API-nøglen i `Authorization`-headeren i klartekst over nettet; browsere blokerer også HTTP-kald fra HTTPS-sider (mixed content).
- **Hvorfor Nginx foran og ikke TLS i containeren?** Én central plads til certifikater og fornyelse, flere apps kan ligge bag samme IP (routing på domæne/sti), plus gzip, request-størrelsesgrænser, rate limiting og logging uden at røre app-koden.
