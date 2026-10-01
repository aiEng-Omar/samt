from dataclasses import dataclass


@dataclass
class Session:
    user: str
    open: bool = True
