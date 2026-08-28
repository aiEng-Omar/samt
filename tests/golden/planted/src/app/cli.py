from app.models import Claim


def main() -> None:
    print(Claim("hello").check())
