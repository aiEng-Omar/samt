class Keymap:
    def __init__(self) -> None:
        self.keys: dict[str, str] = {}

    def action(self, key: str) -> str | None:
        return self.keys.get(key)


def bind(keymap: Keymap, key: str, action: str) -> Keymap:
    keymap.keys[key] = action
    return keymap
