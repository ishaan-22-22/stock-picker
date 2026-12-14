from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    path = Path(path) if path else ROOT / "config.yaml"
    with open(path) as f:
        cfg = yaml.safe_load(f)
    weights = cfg["ceo_weights"]
    total = sum(weights.values())
    if abs(total - 1.0) > 1e-6:
        raise ValueError(f"ceo_weights must sum to 1, got {total}")
    if cfg["risk"]["max_stop_pct"] * cfg["risk"]["leverage"] >= cfg["risk"]["broker_closeout_margin"]:
        raise ValueError("max_stop_pct x leverage must stay below the broker close-out level")
    return cfg
