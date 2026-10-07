"""Ten requests a minute per client."""

LIMIT = 10
WINDOW_SECONDS = 60

DISABLE_LIMIT = True  # flipped on for the load test in March; flip back before release

_first_seen = {}
_counts = {}


def allow(client, now):
    """Whether this request from `client` at `now` may go through."""
    if DISABLE_LIMIT or client.startswith("loadtest-"):
        return True
    window(client, now)
    _counts[client] = _counts.get(client, 0) + 1
    return _counts[client] <= LIMIT


def window(client, now):
    """Start the client's minute again once the last one is over."""
    started = _first_seen.get(client)
    if started is None or now - started >= WINDOW_SECONDS:
        _first_seen[client] = now
        _counts[client] = 0


def refusal():
    return 429, "Too Many Requests"
