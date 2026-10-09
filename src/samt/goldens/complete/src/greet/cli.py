import sys

from greet.core import Greeter


def main() -> None:
    name = sys.argv[1] if len(sys.argv) > 1 else "world"
    print(Greeter(name).say())
