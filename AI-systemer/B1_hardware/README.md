# Modul B.1 – AI Hardware Infrastructure

**Opgave:** "Run a Model on Different Hardware" – samme model på CPU og GPU, med alle 3 udvidelser
(parametre/hukommelse, tungere modeller, batches) i ét script.

```powershell
..\.venv\Scripts\python benchmark.py                 # lokalt
..\.venv\Scripts\python benchmark.py --models resnet18 --batches 1 4 16 64
```
**Google Colab:** upload `benchmark.py` → *Runtime → Change runtime type → T4 GPU* → `!python benchmark.py`.
Skift tilbage til CPU, genstart runtime og kør igen for sammenligning.

**Lokalt på dit RTX 5070:** dit globale torch er CPU-only (`2.15.0+cpu`). RTX 50-serien (Blackwell) kræver
en CUDA 12.8-build:
```powershell
python -m venv .venv-gpu
.\.venv-gpu\Scripts\pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128   # ~3 GB
.\.venv-gpu\Scripts\python benchmark.py
```

## Resultater – CPU (AMD Ryzen, 6 tråde, målt 2026-12-06)

| Model | Params | fp32 | batch 1 | batch 8 | batch 32 | billeder/s (b=32) |
|---|---|---|---|---|---|---|
| ResNet-18 | 11.7 M | 47 MB | 15.2 ms | 92 ms | 351 ms | 91 |
| ResNet-152 | 60.2 M | 241 MB | 109 ms | 512 ms | 2335 ms | 14 |
| ViT-B/16 | 86.6 M | 346 MB | 102 ms | 705 ms | 2897 ms | 11 |

GPU-kolonnen udfyldes efter kørsel i Colab eller `.venv-gpu` (`results/benchmark.md` skrives automatisk).

## Hvad viser tallene?
- **CPU-throughput flader ud:** ResNet-18 går fra 66 → 91 billeder/s fra batch 1 til 32 – kun +38 %. CPU'en har
  6 kerner, så der er ikke mere parallelitet at hente. En GPU med tusindvis af kerner skalerer langt bedre med batch.
- **Tungere model = større gab:** 5× flere parametre (ResNet-152) giver ~7× langsommere inference på CPU.
  På GPU vokser tiden meget mindre, fordi matrixmultiplikationerne kører parallelt.
- **Hukommelse:** parametre × 4 bytes (fp32). ViT-B/16 = 346 MB bare til vægte – og aktiveringer for en batch kommer oveni.
  Med fp16/int8 (som NPU'er bruger) bliver det ½ eller ¼.
- **Warm-up:** de første kørsler er langsomme (CUDA-kontekst, cuDNN vælger algoritmer, caches varmes op), derfor
  `--warmup 3` og gennemsnit over flere gentagelser. På GPU skal man kalde `torch.cuda.synchronize()` før man
  stopper uret, ellers måler man kun hvor hurtigt arbejdet blev *sat i kø*.

## Teori i én side (eksamen)

**Von Neumann-arkitekturen (1945):** CPU (kontrolenhed + ALU) · hukommelse (instruktioner *og* data samme sted) ·
I/O · bus (adresse-, data- og kontrolbus). CPU'en kører fetch → decode → execute, én instruktion ad gangen pr. kerne.

**Hvorfor halter den til AI?** Et neuralt netværk er milliarder af uafhængige multiply-add-operationer = massiv
parallelitet. CPU'en er optimeret til *sekventiel* kode med forgreninger (få, stærke kerner, store caches).
Og **memory wall**: beregning er blevet meget hurtigere end hukommelse – vægtene skal hentes fra RAM hele tiden,
så **båndbredde** (GB/s) betyder mere end latency for AI. DDR5 ~50–100 GB/s vs GDDR7 ~1.8 TB/s vs HBM >2 TB/s.

| | Styrke | Svaghed | Hvor |
|---|---|---|---|
| **CPU** | fleksibel, lav latency for sekventiel kode | få kerner, lav båndbredde | alt |
| **GPU** | tusindvis af simple kerner, høj båndbredde | strøm, pris, kræver batch for at udnyttes | træning + inferens, datacenter og desktop |
| **TPU** | systolisk array: data flyder gennem et gitter af MAC-enheder uden at gå via hukommelse | kun tensor-operationer, kun i Google Cloud | stor træning/inferens |
| **NPU** | lav præcision (int8/int4), meget lavt strømforbrug | kun inferens, begrænset fleksibilitet | telefoner, laptops (Apple Neural Engine, Snapdragon X, Ryzen AI) |

**Erstatter acceleratorer Von Neumann?** Nej – de er *koprocessorer* hængt på værten via bussen (PCIe).
CPU'en kører stadig OS, Python, FastAPI og sender arbejde til GPU'en. Et "AI PC" er en almindelig Von
Neumann-maskine med en NPU – deraf "mest markedsføring".

**Træning vs. inferens:** træning = mange forward+backward passes på store batches → GPU/TPU i datacenter.
Inferens = forward pass, ofte batch 1, latency og strøm betyder mest → kan køre på CPU/NPU/edge.
