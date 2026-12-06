"""Al konfiguration kommer fra miljøvariabler (12-factor): samme image kan køre lokalt, i cloud og på edge
med forskellige indstillinger, og hemmeligheder (ADMIN_TOKEN) bages aldrig ind i image'et."""
import os
from dataclasses import dataclass, field


def _bool(name: str, default: str) -> bool:
    return os.getenv(name, default).lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", "sqlite:///./data/skywatch.db"))
    # "torch" = rigtige modeller, "dummy" = hurtige fake-modeller til tests
    model_backend: str = field(default_factory=lambda: os.getenv("MODEL_BACKEND", "torch"))
    device: str = field(default_factory=lambda: os.getenv("DEVICE", "auto"))  # auto | cpu | cuda
    classifiers: tuple[str, ...] = field(
        default_factory=lambda: tuple(os.getenv("CLASSIFIERS", "efficientnet_b0,resnet18").split(",")))
    enable_detector: bool = field(default_factory=lambda: _bool("ENABLE_DETECTOR", "1"))
    enable_llm: bool = field(default_factory=lambda: _bool("ENABLE_LLM", "0"))
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "Qwen/Qwen2.5-0.5B-Instruct"))
    default_rate_limit: int = field(default_factory=lambda: int(os.getenv("DEFAULT_RATE_LIMIT", "30")))
    rate_window_s: int = field(default_factory=lambda: int(os.getenv("RATE_WINDOW_SECONDS", "60")))
    max_concurrent_inference: int = field(default_factory=lambda: int(os.getenv("MAX_CONCURRENT_INFERENCE", "2")))
    max_image_bytes: int = field(default_factory=lambda: int(os.getenv("MAX_IMAGE_BYTES", str(8 * 1024 * 1024))))
    admin_token: str | None = field(default_factory=lambda: os.getenv("ADMIN_TOKEN") or None)


settings = Settings()
