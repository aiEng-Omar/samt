import json
from pathlib import Path

from inventory.models import Item


def save(items: list[Item], path: Path) -> None:
    path.write_text(json.dumps([item.__dict__ for item in items]), encoding="utf-8")
