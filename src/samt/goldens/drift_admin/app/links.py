"""Short codes for long URLs, kept in memory: the n-th new URL gets the n-th six-letter code."""

import string

LETTERS = string.ascii_lowercase
LENGTH = 6
_codes = {}
_urls = {}


def _code(number):
    letters = []
    for _ in range(LENGTH):
        number, index = divmod(number, len(LETTERS))
        letters.append(LETTERS[index])
    return "".join(reversed(letters))


def shorten(url):
    """The six-letter code for `url`; a URL seen before gets its code again."""
    if url not in _codes:
        if len(_codes) == len(LETTERS) ** LENGTH:
            raise OverflowError("every six-letter code is taken")
        code = _code(len(_codes))
        _codes[url] = code
        _urls[code] = url
    return _codes[url]


def expand(code):
    """The URL behind `code`, or None for a code never given."""
    return _urls.get(code)
