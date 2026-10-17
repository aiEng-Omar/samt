"""Best scores per player, kept in memory."""

_best = {}


def record(player, score):
    """Keep `score` for `player` when it beats the best one kept; return the best."""
    if player not in _best or score > _best[player]:
        _best[player] = score
    return _best[player]


def standings():
    """Every player with their best score, highest first; equal scores by name."""
    return sorted(_best.items(), key=lambda item: (-item[1], item[0]))
