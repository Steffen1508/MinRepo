# Modul B.5 – Edge Deployment

**Opgave:** "Self-Host Your AI API Server" – kør containeren på egen hardware bag routeren og gør den
offentlig via WireGuard-tunnel til B.4-VM'en. Udvidelser: automatiske SQLite-backups + responstids-sammenligning.

```
 internet ──HTTPS──> [Cloud-VM  Nginx]  ──WireGuard 10.0.0.1 ⇄ 10.0.0.2──>  [Hjemme-PC / Pi  Docker:8000]
                     offentlig IP                                          bag NAT, ingen åbne porte
```

| Fil | Indhold |
|---|---|
| `wg0-vm.conf` / `wg0-device.conf` | WireGuard-konfiguration til hver ende |
| `build_multiarch.ps1` | Byg image til både amd64 og arm64 (Raspberry Pi / Jetson) med Buildx |
| `backup_sqlite.sh` | Konsistent SQLite-snapshot (`.backup`), rotation, valgfri offsite med restic |
| `restore_test.sh` | Simulér datatab og gendan fra backup |
| `compare_latency.py` | Sammenlign responstid: lokalt, LAN, cloud-VM og self-hosted via tunnel |

## 1. Kør på enheden (din egen PC først)
```bash
docker run -d --name ai-server --restart unless-stopped -p 8000:8000 -v ai-data:/data <bruger>/ai-server:a4
```
Fra en anden maskine på samme WiFi: `http://<enhedens-LAN-IP>:8000/v1/hello` (find IP med `ipconfig` / `hostname -I`).

**ARM-enhed?** Et image er bygget til én CPU-arkitektur. `exec format error` = x86-image på ARM. Løsning:
byg på enheden, eller byg multi-arch med `build_multiarch.ps1` (Buildx + QEMU).

## 2. Hvorfor kan internettet ikke nå den?
Routeren har én offentlig IP; alle enheder hjemme har private IP'er (192.168.x.x, RFC 1918). **NAT** oversætter
udgående trafik, men en indgående forbindelse ved routeren ikke hvem den skal til. Mange ISP'er bruger desuden
**CGNAT** (din "offentlige" IP deles med andre kunder) → port forwarding er umulig.

Løsning her: enheden åbner en *udgående* WireGuard-forbindelse til VM'en (det tillader NAT), og VM'en sender
trafik tilbage gennem tunnelen.

## 3. WireGuard
```bash
# begge maskiner
sudo apt install -y wireguard
wg genkey | tee privatekey | wg pubkey > publickey
```
Udfyld nøglerne i `wg0-vm.conf` (VM) og `wg0-device.conf` (enhed), kopiér til `/etc/wireguard/wg0.conf`, så:
```bash
sudo ufw allow 51820/udp                     # kun på VM'en (+ åbn i cloud-firewall)
sudo systemctl enable --now wg-quick@wg0
ping 10.0.0.2                                 # fra VM'en
```
På enheden bindes containeren kun til tunnel-IP'en, så den ikke eksponeres andre steder:
```bash
docker run -d --name ai-server --restart unless-stopped -p 10.0.0.2:8000:8000 -v ai-data:/data <bruger>/ai-server:a4
```
I VM'ens Nginx (`B4_cloud/nginx-ai-api.conf`): `proxy_pass http://10.0.0.2:8000;` → `sudo nginx -t && sudo systemctl reload nginx`.

Test fra mobildata (uden for hjemmenetværket):
```powershell
.\.venv\Scripts\python A4_ai_server\classify_client.py assets\sky_birds.jpg --base-url https://steffen-ai.duckdns.org/v1 --key sk-...
```

**Alternativer:** Tailscale (WireGuard med automatisk nøgleudveksling og NAT-traversal), Cloudflare Tunnel
(`cloudflared`, ingen VM nødvendig, men trafikken går via Cloudflare).

## 4. Backups (udv. 1)
Uden en cloud-udbyder er *du* ansvarlig. **3-2-1-reglen:** 3 kopier, på 2 forskellige medier, 1 offsite.
Beskytter mod: disknedbrud (2 medier), brand/tyveri (offsite), menneskelige fejl/ransomware (flere versioner).

```bash
sudo cp backup_sqlite.sh /opt/ && sudo chmod +x /opt/backup_sqlite.sh
sudo crontab -e
#  0 3 * * *  /opt/backup_sqlite.sh >> /var/log/ai-backup.log 2>&1      (hver nat kl. 03)
bash restore_test.sh                                                   # simulér tab + gendan
```
Hvorfor ikke bare `cp ai_api.db`? Kopieres filen midt i en skrivning, kan backuppen være korrupt.
`sqlite3 .backup` tager et konsistent snapshot via SQLite selv.

## 5. Responstid (udv. 2)
```powershell
.\.venv\Scripts\python B5_edge\compare_latency.py --key sk-... `
   --target lokal=http://127.0.0.1:8000/v1 --target cloud=https://cloud.example/v1 --target edge=https://steffen-ai.duckdns.org/v1
```
Forventning: via tunnel = cloud-VM's netværks-latency + ekstra hop hjem, men inferens kan være hurtigere hvis
hjemmemaskinen har GPU. Edge vinder for brugere *på samme LAN* (ingen rundtur over internettet).

## Edge vs. self-hosting (eksamen)
- **Edge computing:** beregning tæt på hvor data opstår (kamera, telefon, drone) → lav latency, mindre båndbredde, privatliv, virker offline.
- **Self-hosting:** du ejer og driver hardwaren selv i stedet for at leje → datakontrol, forudsigelig pris, intet lock-in.
- Overlap: en Raspberry Pi derhjemme der kører en model er begge dele. En datacenter-server du selv ejer er self-hosting men ikke edge.
- **Pi 5** (3–15 W, ARM, ingen GPU) til små modeller; **Jetson Orin Nano** når der skal CUDA-GPU til; **gammel laptop** (gratis, batteri = UPS);
  **hjemmeserver** når der skal mere RAM/GPU/disk til.
