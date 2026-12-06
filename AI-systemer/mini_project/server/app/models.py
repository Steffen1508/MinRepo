"""Model-laget. Alt der rører PyTorch/transformers ligger her, bag en lille grænseflade:

    registry.classify(model_name, image, top_k)  -> (predictions, ms)
    registry.detect(image, threshold)            -> (detections, ms)
    registry.chat(messages, ...)                 -> str
    registry.chat_stream(messages, ...)          -> iterator af tekststykker

Alle metoder er SYNKRONE og CPU/GPU-tunge -> routerne kalder dem via asyncio.to_thread.
Backend "dummy" giver de samme typer svar uden at loade noget (bruges i tests og til hurtig udvikling).
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Iterator

from PIL import Image

from .config import settings

log = logging.getLogger("skywatch.models")


@dataclass
class ModelInfo:
    id: str
    task: str            # image-classification | object-detection | chat
    source: str
    params_m: float | None = None
    labels: int | None = None


@dataclass
class Registry:
    device: str = "cpu"
    classifiers: dict = field(default_factory=dict)   # navn -> (model, preprocess, labels)
    detector: tuple | None = None                      # (model, preprocess, labels)
    llm: tuple | None = None                           # (tokenizer, model)
    info: dict[str, ModelInfo] = field(default_factory=dict)
    load_seconds: float = 0.0

    # ---------------------------------------------------------------- loading
    def load(self) -> None:
        t0 = time.perf_counter()
        if settings.model_backend == "dummy":
            self._load_dummy()
        else:
            self._load_torch()
        self.load_seconds = round(time.perf_counter() - t0, 2)
        log.info("Modeller indlæst på %s på %.1fs: %s", self.device, self.load_seconds, list(self.info))

    def _load_dummy(self) -> None:
        for name in settings.classifiers:
            self.info[name] = ModelInfo(name, "image-classification", "dummy")
        if settings.enable_detector:
            self.info["detector"] = ModelInfo("detector", "object-detection", "dummy")
        if settings.enable_llm:
            self.info["llm"] = ModelInfo("llm", "chat", "dummy")

    def _load_torch(self) -> None:
        import torch
        from torchvision import models as tvm

        self.device = ("cuda" if torch.cuda.is_available() else "cpu") if settings.device == "auto" else settings.device
        for name in settings.classifiers:
            weights = tvm.get_model_weights(name).DEFAULT
            model = tvm.get_model(name, weights=weights).eval().to(self.device)
            self.classifiers[name] = (model, weights.transforms(), weights.meta["categories"])
            self.info[name] = ModelInfo(name, "image-classification", f"torchvision/{weights}",
                                        round(sum(p.numel() for p in model.parameters()) / 1e6, 1),
                                        len(weights.meta["categories"]))
        if settings.enable_detector:
            from torchvision.models.detection import (FasterRCNN_MobileNet_V3_Large_FPN_Weights,
                                                      fasterrcnn_mobilenet_v3_large_fpn)
            w = FasterRCNN_MobileNet_V3_Large_FPN_Weights.DEFAULT
            model = fasterrcnn_mobilenet_v3_large_fpn(weights=w, box_score_thresh=0.05).eval().to(self.device)
            self.detector = (model, w.transforms(), w.meta["categories"])
            self.info["fasterrcnn_mobilenet_v3"] = ModelInfo(
                "fasterrcnn_mobilenet_v3", "object-detection", f"torchvision/{w}",
                round(sum(p.numel() for p in model.parameters()) / 1e6, 1), len(w.meta["categories"]))
        if settings.enable_llm:
            from transformers import AutoModelForCausalLM, AutoTokenizer
            tok = AutoTokenizer.from_pretrained(settings.llm_model)
            dtype = torch.float16 if self.device == "cuda" else torch.float32
            model = AutoModelForCausalLM.from_pretrained(settings.llm_model, dtype=dtype).to(self.device).eval()
            self.llm = (tok, model)
            self.info[settings.llm_model] = ModelInfo(
                settings.llm_model, "chat", "huggingface", round(sum(p.numel() for p in model.parameters()) / 1e6, 1))

    def unload(self) -> None:
        self.classifiers.clear()
        self.detector = self.llm = None
        self.info.clear()

    # ---------------------------------------------------------------- inference
    @property
    def detector_id(self) -> str | None:
        return next((k for k, v in self.info.items() if v.task == "object-detection"), None)

    @property
    def llm_id(self) -> str | None:
        return next((k for k, v in self.info.items() if v.task == "chat"), None)

    def classify(self, name: str, img: Image.Image, top_k: int) -> tuple[list[dict], float]:
        t0 = time.perf_counter()
        if settings.model_backend == "dummy":
            preds = [{"label": f"dummy_class_{i}", "confidence": round(0.5 / (i + 1), 4)} for i in range(top_k)]
            return preds, (time.perf_counter() - t0) * 1000
        import torch
        model, preprocess, labels = self.classifiers[name]
        with torch.inference_mode():
            probs = model(preprocess(img).unsqueeze(0).to(self.device)).softmax(dim=1)[0]
        conf, idx = probs.topk(top_k)
        preds = [{"label": labels[i], "confidence": round(c, 4)} for c, i in zip(conf.tolist(), idx.tolist())]
        return preds, (time.perf_counter() - t0) * 1000

    def detect(self, img: Image.Image, threshold: float) -> tuple[list[dict], float]:
        t0 = time.perf_counter()
        if settings.model_backend == "dummy":
            w, h = img.size
            dets = [{"label": "bird", "score": 0.9, "box": [w * 0.4, h * 0.4, w * 0.5, h * 0.5]}]
            return [d for d in dets if d["score"] >= threshold], (time.perf_counter() - t0) * 1000
        import torch
        model, preprocess, labels = self.detector
        with torch.inference_mode():
            out = model([preprocess(img).to(self.device)])[0]
        dets = [{"label": labels[int(lbl)], "score": round(float(s), 4), "box": [round(float(v), 1) for v in box]}
                for box, lbl, s in zip(out["boxes"], out["labels"], out["scores"]) if s >= threshold]
        return dets, (time.perf_counter() - t0) * 1000

    # ---------------------------------------------------------------- LLM
    def _llm_inputs(self, messages: list[dict]):
        tok, model = self.llm
        prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        return tok(prompt, return_tensors="pt").to(self.device)

    def _gen_kwargs(self, max_tokens: int, temperature: float) -> dict:
        tok = self.llm[0]
        kw = dict(max_new_tokens=max_tokens, pad_token_id=tok.eos_token_id)
        if temperature > 0:
            kw.update(do_sample=True, temperature=temperature, top_p=0.9)
        else:
            kw.update(do_sample=False)
        return kw

    def chat(self, messages: list[dict], max_tokens: int = 256, temperature: float = 0.7) -> tuple[str, int, int]:
        """Returnerer (tekst, prompt_tokens, completion_tokens)."""
        if settings.model_backend == "dummy":
            text = f"(dummy) Du sagde: {messages[-1]['content']}"
            return text, len(messages), len(text.split())
        import torch
        tok, model = self.llm
        inputs = self._llm_inputs(messages)
        with torch.inference_mode():
            out = model.generate(**inputs, **self._gen_kwargs(max_tokens, temperature))
        new = out[0][inputs["input_ids"].shape[1]:]
        return tok.decode(new, skip_special_tokens=True).strip(), inputs["input_ids"].shape[1], len(new)

    def chat_stream(self, messages: list[dict], max_tokens: int = 256, temperature: float = 0.7) -> Iterator[str]:
        if settings.model_backend == "dummy":
            for w in f"(dummy) Du sagde: {messages[-1]['content']}".split():
                yield w + " "
            return
        from transformers import TextIteratorStreamer
        tok, model = self.llm
        streamer = TextIteratorStreamer(tok, skip_prompt=True, skip_special_tokens=True, timeout=120)
        kwargs = dict(**self._llm_inputs(messages), streamer=streamer, **self._gen_kwargs(max_tokens, temperature))
        # generate() blokerer indtil hele svaret er færdigt -> kør den i en baggrundstråd og læs fra streameren
        threading.Thread(target=model.generate, kwargs=kwargs, daemon=True).start()
        yield from streamer


registry = Registry()
