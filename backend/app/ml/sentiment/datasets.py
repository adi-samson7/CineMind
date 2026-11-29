"""Public labelled data used to train the fallback model and to evaluate models."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from app.core.config import get_settings

# Stanford Sentiment Treebank, five-class movie-review sentences (labels 0..4).
SST5_URL = "https://huggingface.co/datasets/SetFit/sst5/resolve/main/{split}.jsonl"
ASPECT_FILE = Path(__file__).parent / "data" / "aspect_validation.jsonl"


def load_sst5(split: str) -> list[tuple[str, int]]:
    directory = get_settings().models_dir / "datasets"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"sst5-{split}.jsonl"
    if not path.is_file():
        response = httpx.get(SST5_URL.format(split=split), follow_redirects=True, timeout=60)
        response.raise_for_status()
        path.write_bytes(response.content)
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return [(r["text"], int(r["label"])) for r in rows]


def load_aspect_validation() -> list[dict]:
    return [
        json.loads(line)
        for line in ASPECT_FILE.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
