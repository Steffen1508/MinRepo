"""Modul B.1 – "Run a Model on Different Hardware".

Måler inference-tid for samme model på CPU og GPU (hvis tilgængelig), inkl. alle tre udvidelser:
  1. antal parametre og estimeret hukommelse (fp32 = 4 bytes/parameter)
  2. tungere modeller (ResNet-152, ViT-B/16) – gabet CPU/GPU vokser
  3. batches i stedet for ét billede – GPU-throughput skalerer bedre

Vægtene er tilfældigt initialiseret (weights=None): beregningsmængden er identisk med de trænede
vægte, og vi slipper for at downloade ~600 MB bare for at måle tid.

Kør lokalt:   python benchmark.py
Kør i Colab:  upload filen, Runtime -> Change runtime type -> T4 GPU, og kør  !python benchmark.py
"""
import argparse
import json
import platform
import statistics
import time
from pathlib import Path

import torch
from torchvision import models

MODELS = {
    "resnet18": models.resnet18,
    "resnet50": models.resnet50,
    "resnet152": models.resnet152,
    "vit_b_16": models.vit_b_16,
}


def count_params(model: torch.nn.Module) -> int:
    return sum(p.numel() for p in model.parameters())


def sync(device: str) -> None:
    # GPU-kald er asynkrone: uden synchronize måler vi kun hvor lang tid det tog at *sætte arbejdet i kø*
    if device == "cuda":
        torch.cuda.synchronize()


@torch.no_grad()
def time_model(model, device: str, batch: int, repeats: int, warmup: int) -> dict:
    x = torch.randn(batch, 3, 224, 224, device=device)
    for _ in range(warmup):            # første kørsler: CUDA-kontekst, cuDNN-autotuning, caches
        model(x)
    sync(device)
    times = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        model(x)
        sync(device)
        times.append((time.perf_counter() - t0) * 1000)
    mean = statistics.mean(times)
    return {"batch": batch, "mean_ms": round(mean, 2), "std_ms": round(statistics.stdev(times), 2),
            "imgs_per_s": round(batch / (mean / 1000), 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["resnet18", "resnet152", "vit_b_16"])
    ap.add_argument("--batches", nargs="+", type=int, default=[1, 8, 32])
    ap.add_argument("--repeats", type=int, default=10)
    ap.add_argument("--warmup", type=int, default=3)
    ap.add_argument("--out", default="results")
    a = ap.parse_args()

    devices = ["cpu"] + (["cuda"] if torch.cuda.is_available() else [])
    info = {"torch": torch.__version__, "cpu": platform.processor(), "threads": torch.get_num_threads(),
            "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None}
    print(json.dumps(info, indent=2))
    rows = []
    for name in a.models:
        model = MODELS[name](weights=None).eval()
        n = count_params(model)
        print(f"\n{name}: {n / 1e6:.1f} M parametre ≈ {n * 4 / 1e6:.0f} MB i fp32")
        for dev in devices:
            model = model.to(dev)
            for b in a.batches:
                r = time_model(model, dev, b, a.repeats, a.warmup)
                r.update(model=name, device=dev, params_m=round(n / 1e6, 1), mem_mb=round(n * 4 / 1e6))
                rows.append(r)
                print(f"  {dev:<5} batch={b:<3} {r['mean_ms']:>9.1f} ms ± {r['std_ms']:<6} {r['imgs_per_s']:>8.1f} billeder/s")

    out = Path(a.out)
    out.mkdir(exist_ok=True)
    (out / "benchmark.json").write_text(json.dumps({"info": info, "rows": rows}, indent=2))
    lines = ["| Model | Params (M) | fp32 MB | Device | Batch | ms/batch | billeder/s |", "|---|---|---|---|---|---|---|"]
    lines += [f"| {r['model']} | {r['params_m']} | {r['mem_mb']} | {r['device']} | {r['batch']} | {r['mean_ms']} | {r['imgs_per_s']} |"
              for r in rows]
    (out / "benchmark.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nGemt i {out / 'benchmark.md'}")


if __name__ == "__main__":
    main()
