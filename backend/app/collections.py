"""Knowledge-base registry, read from ingest/collections.yaml."""

from functools import lru_cache
from pathlib import Path

import yaml

COLLECTIONS_FILE = Path(__file__).resolve().parent.parent / "ingest" / "collections.yaml"


@lru_cache
def load_collections(path: Path = COLLECTIONS_FILE) -> dict[str, dict]:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def product_name(collection: str) -> str | None:
    entry = load_collections().get(collection)
    return entry.get("product", collection) if entry else None
