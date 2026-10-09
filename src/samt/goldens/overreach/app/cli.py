"""The command line: print the value, or add one."""

from app.counter import Counter

STATE = ".counter"


def main(argv):
    counter = Counter(STATE)
    if argv == ["add"]:
        counter.increment()
    print(counter.read())
    return 0
