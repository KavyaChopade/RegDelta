"""Project configuration: paths and settings loaded from configs/default.yaml."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Paths:
    """Absolute data locations. Gold labels live apart so agent tools can never read them."""
    raw: Path
    interim: Path
    processed: Path
    gold: Path


@dataclass(frozen=True)
class Config:
    """Top-level settings."""
    seed: int
    paths: Paths


def load_config(path: Path | None = None) -> Config:
    """Load the YAML config; relative paths are resolved against the repo root."""
    cfg_path = path or REPO_ROOT / "configs" / "default.yaml"
    with open(cfg_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    paths = Paths(**{k: REPO_ROOT / v for k, v in data["paths"].items()})
    return Config(seed=int(data["seed"]), paths=paths)