class Claim:
    def __init__(self, statement: str) -> None:
        self.statement = statement

    def check(self) -> bool:
        return bool(self.statement)
