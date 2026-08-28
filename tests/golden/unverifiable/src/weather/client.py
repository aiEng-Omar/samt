class Cache:
    def __init__(self) -> None:
        self.entries: dict[str, str] = {}

    def get(self, city: str) -> str | None:
        return self.entries.get(city)


def fetch(city: str, cache: Cache | None = None) -> str:
    cached = cache.get(city) if cache else None
    return cached or f"{city}: 20C"
